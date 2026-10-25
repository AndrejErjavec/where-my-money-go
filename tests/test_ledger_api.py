import asyncio
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.cache import CategoryCache
from app.categorizer import PROMPT_VERSION, CategorizationError
from app.import_service import import_csv
from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.review import ReviewStore, group_id
from app.tag_store import TagStore
from app.taxonomy import CategoryDraft, ClassifierVersion

HEADER = "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"
SHOP = "TEST-ACCOUNT;22.04.2026;;0,29;SHOP;EUR;Merchant\n"
CAFE = "TEST-ACCOUNT;23.04.2026;;2,50;CAFE;EUR;Cafe\n"
INCOME = "TEST-ACCOUNT;24.04.2026;1234567890,01;;PAY;EUR;Employer\n"


class Provider:
    classifier = ClassifierVersion("synthetic-model", PROMPT_VERSION)

    def __init__(self):
        self.calls = []
        self.fail = False

    def classify_batch(self, descriptions, categories, usage):
        self.calls.append(list(descriptions))
        usage.api_calls += 1
        if self.fail:
            raise CategorizationError("Synthetic failure")
        usage.input_tokens += 10
        usage.output_tokens += 5
        return {name: categories[0].name for name in descriptions}


class LedgerApiTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = TagStore(Path(directory.name) / "test.sqlite3")
        self.provider = Provider()
        self.service = LedgerService(self.store, self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def upload(self, rows=SHOP + CAFE, **data):
        return self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", (HEADER + rows).encode(), "text/csv")},
            data=data,
        )

    def count(self, table):
        with closing(self.store.ledger.connect()) as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_column_mismatch_reports_counts_without_writes_or_ai_calls(self):
        response = self.upload(SHOP + "TEST-ACCOUNT;22.04.2026;;0,29;SHOP\n")
        self.assertEqual(response.status_code, 422)
        self.assertIn("expected 7, found 5", response.json()["detail"])
        self.assertEqual(self.count("transactions"), 0)
        self.assertEqual(self.count("imports"), 0)
        self.assertEqual(self.provider.calls, [])

    def test_omitted_trailing_optional_cell_imports_and_retries_without_duplicates(self):
        rows = "TEST-ACCOUNT;22.04.2026;;0,29;SHOP;EUR\n"
        response = self.upload(rows, classify="false")
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["imported"]["inserted_count"], 1)
        history = self.client.get("/api/ledger/transactions").json()["entries"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["amount"], "0.29")
        self.assertEqual(history[0]["namen"], "SHOP")
        self.assertIsNone(history[0]["counterparty"])
        repeated = self.upload(rows, classify="false")
        self.assertEqual(repeated.status_code, 200, repeated.text)
        self.assertTrue(repeated.json()["imported"]["already_imported"])
        self.assertEqual(self.count("transactions"), 1)
        self.assertEqual(self.count("imports"), 1)
        self.assertEqual(self.provider.calls, [])

    def test_upload_history_and_get_status_never_repeat_provider_work(self):
        response = self.upload(SHOP + CAFE + INCOME)
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertEqual(result["status"]["classification_status"], "completed")
        self.assertEqual(result["classification"]["api_calls"], 1)
        import_id = result["imported"]["import_id"]
        self.assertEqual(self.count("transactions"), 3)
        context = self.client.get("/api/ledger/context").json()
        self.assertEqual(context["accounts"][0]["account_number"], "TEST-ACCOUNT")
        self.assertEqual(len(context["taxonomies"]), 1)
        self.assertEqual(
            self.client.get(f"/api/ledger/imports/{import_id}").json()["covered_count"], 3
        )
        page = self.client.get(
            "/api/ledger/transactions", params={"import_id": import_id, "limit": 2}
        ).json()
        self.assertEqual((page["total"], page["limit"], page["offset"]), (3, 2, 0))
        self.assertEqual([row["amount"] for row in page["entries"]], ["1234567890.01", "2.50"])
        self.assertEqual(page["entries"][0]["transaction_date"], "2026-04-24")
        self.assertEqual(page["entries"][0]["counterparty"], "Employer")
        self.assertEqual(page["entries"][0]["tag"]["source"], "ai")
        last = self.client.get("/api/ledger/transactions", params={"offset": 2}).json()["entries"]
        self.assertEqual(last[0]["amount"], "0.29")
        repeated = self.upload(SHOP + CAFE + INCOME)
        self.assertEqual(repeated.status_code, 200)
        self.assertTrue(repeated.json()["imported"]["already_imported"])
        self.assertIsNone(repeated.json()["classification"])
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(self.count("imports"), 1)

    def test_failed_classification_persists_and_retry_reuses_successful_cache(self):
        self.provider.fail = True
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertEqual(result["classification"]["status"], "failed")
        self.assertIsNone(result["classification"]["estimated_cost_usd"])
        self.assertEqual(result["status"]["pending_count"], 2)
        self.assertEqual(self.count("transactions"), 2)
        import_id = result["imported"]["import_id"]
        self.assertEqual(self.upload().status_code, 200)
        self.assertEqual(len(self.provider.calls), 1)
        self.provider.fail = False
        retry = self.client.post(f"/api/ledger/imports/{import_id}/classify", json={})
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(retry.json()["status"]["pending_count"], 0)
        again = self.client.post(f"/api/ledger/imports/{import_id}/classify", json={})
        self.assertEqual(again.json()["classification"]["api_calls"], 0)
        self.assertEqual(len(self.provider.calls), 2)
        self.assertEqual(self.count("transactions"), 2)
        self.assertEqual(self.count("imports"), 1)

    def test_cache_only_upload_and_retry_do_not_construct_provider(self):
        response = self.upload(classify="false")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["classification"])
        import_id = response.json()["imported"]["import_id"]
        cache = CategoryCache(self.store.ledger.path)
        cache.confirm({"SHOP": "Unknown", "CAFE": "Bank fees"})
        response = self.client.post(
            f"/api/ledger/imports/{import_id}/classify", json={"classify": False}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"]["pending_count"], 0)
        self.assertEqual(response.json()["status"]["unknown_count"], 1)
        self.assertEqual(self.provider.calls, [])
        self.assertTrue(
            all(
                row["tag"]["reviewed"]
                for row in self.client.get("/api/ledger/transactions").json()["entries"]
            )
        )

    def test_overlap_is_atomic_and_resubmission_links_existing_transaction(self):
        first = self.upload(SHOP).json()
        response = self.upload()
        self.assertEqual(response.status_code, 409, response.text)
        result = response.json()
        self.assertIsNone(result["status"])
        candidate = result["imported"]["conflicts"][0]
        self.assertEqual(candidate["row_number"], 2)
        self.assertEqual((self.count("transactions"), self.count("imports")), (1, 1))
        self.assertEqual(len(self.provider.calls), 1)
        response = self.upload(
            decisions=json.dumps(
                [{"row_number": 2, "transaction_id": candidate["transaction_ids"][0]}]
            )
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["imported"]["reused_count"], 1)
        self.assertEqual((self.count("transactions"), self.count("imports")), (2, 2))
        self.assertNotEqual(
            first["imported"]["import_id"], response.json()["imported"]["import_id"]
        )
        self.assertEqual(self.provider.calls[-1], ["CAFE"])

    def test_validation_and_ownership_reject_before_financial_writes(self):
        for data in ({"account_id": "foreign"}, {"taxonomy_id": "foreign"}):
            self.assertEqual(self.upload(**data).status_code, 404)
        self.assertEqual(self.upload("TEST-ACCOUNT;bad-date;;1;SHOP;EUR;\n").status_code, 422)
        self.assertEqual(self.upload(decisions="not-json").status_code, 422)
        self.assertEqual(
            self.upload(
                decisions='[{"row_number":2,"transaction_id":null,"owner_id":"other"}]'
            ).status_code,
            422,
        )
        self.assertEqual(self.upload(max_batches="15").status_code, 422)
        response = self.client.post(
            "/api/ledger/imports", files={"file": ("synthetic.csv", b"x" * (10 * 1024 * 1024 + 1))}
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.count("transactions"), 0)
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.client.get("/api/ledger/imports/foreign").status_code, 404)
        self.assertEqual(
            self.client.get("/api/ledger/transactions?account_id=foreign").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/ledger/transactions?import_id=foreign").status_code, 404
        )
        self.assertEqual(
            self.client.post("/api/ledger/imports/foreign/classify", json={}).status_code, 404
        )
        self.assertEqual(
            self.client.post(
                "/api/ledger/imports/foreign/classify", json={"owner_id": "other"}
            ).status_code,
            422,
        )
        self.assertEqual(self.client.get("/api/ledger/transactions?limit=101").status_code, 422)
        self.assertEqual(
            self.client.get(
                "/api/ledger/transactions?date_from=2026-12-31&date_to=2026-01-01"
            ).status_code,
            422,
        )

    def test_history_filters_and_stable_order_for_equal_dates(self):
        self.upload(SHOP + CAFE + INCOME + CAFE.replace("CAFE", "OTHER"))
        page = self.client.get(
            "/api/ledger/transactions?direction=expense&date_from=2026-04-23&date_to=2026-04-23"
        ).json()
        self.assertEqual(page["total"], 2)
        ids = [row["id"] for row in page["entries"]]
        self.assertEqual(ids, sorted(ids, reverse=True))
        self.assertEqual(
            self.client.get("/api/ledger/transactions?direction=income").json()["total"], 1
        )

    def test_provider_configuration_failure_is_reported_after_persistence(self):
        self.service = LedgerService(self.store)
        with patch(
            "app.ai_provider.LedgerAIProvider", side_effect=CategorizationError("not configured")
        ):
            result = self.upload().json()
        self.assertEqual(result["classification"]["status"], "failed")
        self.assertEqual(self.count("transactions"), 2)
        self.assertEqual(
            self.client.get(f"/api/ledger/imports/{result['imported']['import_id']}").status_code,
            200,
        )

    def test_upload_service_runs_outside_async_event_loop(self):
        original = self.service.upload

        def upload(*args, **kwargs):
            with self.assertRaises(RuntimeError):
                asyncio.get_running_loop()
            return original(*args, **kwargs)

        with patch.object(self.service, "upload", side_effect=upload):
            self.assertEqual(self.upload(classify="false").status_code, 201)

    def test_history_invalidates_old_tags_after_human_decisions_and_cache_maintenance(self):
        result = self.upload(SHOP).json()
        import_id = result["imported"]["import_id"]
        cache = CategoryCache(self.store.ledger.path)
        cache.confirm({"SHOP": "Unknown"})
        history = self.client.get("/api/ledger/transactions").json()["entries"][0]
        self.assertIsNone(history["tag"])
        self.assertTrue(history["tag_stale"])
        self.assertEqual(
            self.client.get(f"/api/ledger/imports/{import_id}").json()["pending_count"], 1
        )
        self.client.post(f"/api/ledger/imports/{import_id}/classify", json={"classify": False})
        self.assertEqual(
            self.client.get("/api/ledger/transactions").json()["entries"][0]["tag"][
                "category_name"
            ],
            "Unknown",
        )
        review = ReviewStore(cache)
        review.import_csv((HEADER + SHOP).encode(), "synthetic.csv")
        rule_id = group_id("SHOP", "expense", "Merchant")
        review.save(
            [{"id": rule_id, "category": "Bank fees", "revision": 0}], {"Bank fees", "Unknown"}
        )
        self.assertIsNone(self.client.get("/api/ledger/transactions").json()["entries"][0]["tag"])
        self.client.post(f"/api/ledger/imports/{import_id}/classify", json={"classify": False})
        tag = self.client.get("/api/ledger/transactions").json()["entries"][0]["tag"]
        self.assertEqual((tag["category_name"], tag["source"]), ("Bank fees", "exact_rule"))
        self.store.clear_suggestions("local", result["status"]["taxonomy_id"])
        self.assertEqual(
            self.client.get(f"/api/ledger/imports/{import_id}").json()["pending_count"], 0
        )
        self.assertEqual(len(self.provider.calls), 1)

    def test_taxonomy_changes_make_old_projections_stale_until_explicit_refresh(self):
        result = self.upload().json()
        old = self.store.default_taxonomy()
        self.store.revise_taxonomy(
            "local",
            old.taxonomy_id,
            old.revision,
            [CategoryDraft(c.definition, c.id) for c in reversed(old.categories)],
        )
        page = self.client.get("/api/ledger/transactions").json()
        self.assertTrue(all(row["tag_stale"] and row["tag"] is None for row in page["entries"]))
        self.assertEqual(
            self.client.get(f"/api/ledger/imports/{result['imported']['import_id']}").json()[
                "pending_count"
            ],
            2,
        )
        response = self.client.post(
            f"/api/ledger/imports/{result['imported']['import_id']}/classify",
            json={"classify": False},
        )
        self.assertEqual(response.json()["status"]["pending_count"], 2)
        self.assertEqual(len(self.provider.calls), 1)
        refreshed = self.client.post(
            f"/api/ledger/imports/{result['imported']['import_id']}/classify", json={}
        )
        self.assertEqual(refreshed.json()["status"]["pending_count"], 0)
        self.assertEqual(len(self.provider.calls), 2)

    def test_budgeted_partial_import_can_continue_without_reingestion(self):
        rows = "".join(f"TEST-ACCOUNT;22.04.2026;;1;SHOP {i};EUR;Merchant\n" for i in range(80))
        result = self.upload(rows, max_batches="1").json()
        self.assertEqual(result["classification"]["status"], "partial")
        self.assertEqual(result["status"]["pending_count"], 5)
        import_id = result["imported"]["import_id"]
        result = self.client.post(
            f"/api/ledger/imports/{import_id}/classify", json={"max_batches": 1}
        ).json()
        self.assertEqual(result["status"]["pending_count"], 0)
        self.assertEqual([len(call) for call in self.provider.calls], [75, 5])
        self.assertEqual((self.count("imports"), self.count("transactions")), (1, 80))

    def test_existing_foreign_records_are_not_accessible_or_counted(self):
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("INSERT INTO owners(id) VALUES ('other')")
            db.execute(
                "INSERT INTO accounts(id,owner_id,name,currency) VALUES ('foreign','other','Other','EUR')"
            )
        imported = import_csv(
            self.store.ledger, (HEADER + SHOP).encode(), owner_id="other", account_id="foreign"
        )
        self.assertEqual(self.client.get("/api/ledger/transactions").json()["total"], 0)
        self.assertEqual(
            self.client.get(f"/api/ledger/imports/{imported.import_id}").status_code, 404
        )
        self.assertEqual(
            self.client.post(
                f"/api/ledger/imports/{imported.import_id}/classify", json={}
            ).status_code,
            404,
        )
        self.assertEqual(self.upload(account_id="foreign").status_code, 404)
        context = self.client.get("/api/ledger/context").json()
        self.assertEqual([account["id"] for account in context["accounts"]], ["default"])
        self.assertEqual(self.provider.calls, [])

    def test_one_suggestion_resolves_repeated_descriptions_across_large_import(self):
        rows = "".join(f"TEST-ACCOUNT;22.04.2026;;{i + 1};SHOP;EUR;Merchant\n" for i in range(1005))
        response = self.upload(rows)
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertEqual(result["status"]["pending_count"], 0)
        self.assertEqual(result["status"]["covered_count"], 1005)
        self.assertEqual(self.provider.calls, [["SHOP"]])

    def test_storage_initialization_failure_has_a_safe_service_unavailable_response(self):
        saved_override = app.dependency_overrides.pop(get_ledger_service)
        try:
            with patch(
                "app.ledger_api.TagStore", side_effect=sqlite3.OperationalError("private path")
            ):
                response = self.client.get("/api/ledger/context")
        finally:
            app.dependency_overrides[get_ledger_service] = saved_override
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.text)

    def test_candidate_filter_is_bounded_and_scoped_to_owner(self):
        self.upload(SHOP + CAFE)
        history = self.client.get("/api/ledger/transactions").json()["entries"]
        chosen = history[1]["id"]
        response = self.client.get(
            "/api/ledger/transactions",
            params=[("transaction_id", chosen), ("transaction_id", "foreign-or-missing")],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual([entry["id"] for entry in response.json()["entries"]], [chosen])
        response = self.client.get(
            "/api/ledger/transactions", params=[("transaction_id", "x")] * 101
        )
        self.assertEqual(response.status_code, 422)

    def test_history_preserves_explicit_negative_csv_sign_without_changing_direction(self):
        response = self.upload(SHOP.replace("0,29", "-0,29"), classify="false")
        self.assertEqual(response.status_code, 201, response.text)
        entry = self.client.get("/api/ledger/transactions").json()["entries"][0]
        self.assertEqual((entry["amount"], entry["direction"]), ("-0.29", "expense"))

    def test_blank_optional_model_configuration_uses_default_before_any_provider_call(self):
        with patch.dict("os.environ", {"OPENAI_MODEL": ""}):
            service = LedgerService(self.store)
        self.assertEqual(service.classifier.model, "gpt-6-luna")
        self.assertEqual(self.provider.calls, [])
