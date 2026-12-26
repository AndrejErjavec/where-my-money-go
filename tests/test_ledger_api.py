import asyncio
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

    def test_detected_account_binds_default_then_matches_or_creates_by_number(self):
        other = SHOP.replace("TEST-ACCOUNT", "OTHER-ACCOUNT")
        first = self.upload(SHOP, detect_account="true", classify="false").json()["imported"]
        self.assertEqual((first["account_id"], first["account_created"]), ("default", False))
        self.assertEqual(self.count("accounts"), 1)
        second = self.upload(other, detect_account="true", classify="false")
        self.assertEqual(second.status_code, 201, second.text)
        created = second.json()["imported"]
        self.assertTrue(created["account_created"])
        self.assertNotEqual(created["account_id"], "default")
        self.assertEqual(self.count("accounts"), 2)
        accounts = {a["id"]: a for a in self.client.get("/api/ledger/context").json()["accounts"]}
        self.assertEqual(accounts[created["account_id"]]["account_number"], "OTHER-ACCOUNT")
        self.assertEqual(accounts[created["account_id"]]["currency"], "EUR")
        again = self.upload(other, detect_account="true", classify="false").json()["imported"]
        self.assertEqual(
            (again["account_id"], again["account_created"], again["already_imported"]),
            (created["account_id"], False, True),
        )
        self.assertEqual(self.count("accounts"), 2)
        self.assertEqual(self.provider.calls, [])

    def test_failed_detection_creates_no_account_and_explicit_mismatch_still_fails(self):
        self.upload(SHOP, detect_account="true", classify="false")
        mixed = SHOP.replace("TEST-ACCOUNT", "A-ONE") + CAFE.replace("TEST-ACCOUNT", "A-TWO")
        self.assertEqual(self.upload(mixed, detect_account="true").status_code, 422)
        self.assertEqual(self.count("accounts"), 1)
        mismatch = self.upload(
            SHOP.replace("TEST-ACCOUNT", "OTHER-ACCOUNT"), account_id="default", classify="false"
        )
        self.assertEqual(mismatch.status_code, 422, mismatch.text)
        self.assertEqual(self.count("accounts"), 1)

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

    def test_overlap_automatically_links_existing_transaction(self):
        first = self.upload(SHOP).json()
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["imported"]["reused_count"], 1)
        self.assertEqual(response.json()["imported"]["inserted_count"], 1)
        self.assertEqual(response.json()["imported"]["conflicts"], [])
        self.assertEqual((self.count("transactions"), self.count("imports")), (2, 2))
        self.assertNotEqual(
            first["imported"]["import_id"], response.json()["imported"]["import_id"]
        )
        self.assertEqual(self.provider.calls, [["SHOP"], ["CAFE"]])

    def test_review_tagging_is_scoped_and_preserves_confirmed_unknown(self):
        self.upload(SHOP + CAFE + INCOME, classify="false")
        CategoryCache(self.store.ledger.path).confirm({"SHOP": "Unknown"})
        groups = self.client.get("/api/ledger/review/groups").json()
        chosen = [g["id"] for g in groups["entries"] if g["namen"] != "PAY"]
        self.assertTrue(all(g["untagged_count"] == 1 for g in groups["entries"]))
        with self.assertLogs("app.classification_service", "INFO") as logs:
            response = self.client.post(
                "/api/ledger/review/classify",
                json={
                    "taxonomy_version": groups["taxonomy_version"],
                    "group_ids": chosen,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual((result["selected_count"], result["pending_count"]), (2, 0))
        self.assertEqual(self.provider.calls, [["CAFE"]])
        batch = result["classification"]["provider_responses"][0]
        self.assertEqual(batch["status"], "success")
        self.assertEqual(batch["items"], [{"id": "0", "namen": "CAFE", "category": "Bank fees"}])
        self.assertTrue(any("Tagging success" in line for line in logs.output))
        self.assertFalse(any("CAFE" in line or "SHOP" in line for line in logs.output))
        refreshed = {
            g["namen"]: g for g in self.client.get("/api/ledger/review/groups").json()["entries"]
        }
        self.assertEqual(refreshed["SHOP"]["untagged_count"], 0)
        self.assertTrue(refreshed["SHOP"]["reviewed"])
        self.assertEqual(refreshed["PAY"]["untagged_count"], 1)
        again = self.client.post(
            "/api/ledger/review/classify",
            json={
                "taxonomy_version": groups["taxonomy_version"],
                "group_ids": chosen,
            },
        ).json()
        self.assertEqual(again["classification"]["api_calls"], 0)
        self.assertEqual(again["classification"]["provider_responses"], [])
        self.assertEqual(len(self.provider.calls), 1)

    def test_review_tagging_bounds_selection_and_reuses_checkpoint_on_next_attempt(self):
        self.upload(SHOP * 1001, classify="false")
        groups = self.client.get("/api/ledger/review/groups").json()
        body = {
            "taxonomy_version": groups["taxonomy_version"],
            "group_ids": [groups["entries"][0]["id"]],
            "max_batches": 1,
        }
        first = self.client.post("/api/ledger/review/classify", json=body).json()
        self.assertEqual(first["selected_count"], 1000)
        self.assertEqual(first["pending_count"], 1)
        self.assertEqual(first["classification"]["status"], "partial")
        again = self.client.post("/api/ledger/review/classify", json=body).json()
        self.assertEqual(again["pending_count"], 0)
        self.assertEqual(again["classification"]["api_calls"], 0)
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(self.count("transactions"), 1001)

    def test_review_tagging_failure_retains_rows_and_explicit_retry_recovers(self):
        self.upload(classify="false")
        groups = self.client.get("/api/ledger/review/groups").json()
        body = {
            "taxonomy_version": groups["taxonomy_version"],
            "group_ids": [g["id"] for g in groups["entries"]],
        }
        self.provider.fail = True
        with self.assertLogs("app.classification_service", "WARNING"):
            failed = self.client.post("/api/ledger/review/classify", json=body)
        self.assertEqual(failed.status_code, 200, failed.text)
        result = failed.json()
        self.assertEqual(result["classification"]["status"], "failed")
        self.assertEqual(result["pending_count"], 2)
        self.assertEqual(result["classification"]["provider_responses"][0]["status"], "error")
        self.assertNotIn("Synthetic failure", failed.text)
        self.assertEqual((self.count("transactions"), self.count("imports")), (2, 1))
        self.provider.fail = False
        recovered = self.client.post("/api/ledger/review/classify", json=body).json()
        self.assertEqual(recovered["pending_count"], 0)
        self.assertEqual(recovered["classification"]["status"], "completed")

    def test_review_tagging_rejects_invalid_or_stale_scope_before_provider_work(self):
        self.upload(classify="false")
        groups = self.client.get("/api/ledger/review/groups").json()
        body = {
            "taxonomy_version": groups["taxonomy_version"],
            "group_ids": [groups["entries"][0]["id"]],
        }
        for change, status in (
            ({"taxonomy_version": "old"}, 409),
            ({"group_ids": ["a" * 64]}, 404),
            ({"group_ids": body["group_ids"] * 2}, 422),
            ({"group_ids": []}, 422),
            ({"max_batches": 5}, 422),
            ({"owner_id": "other"}, 422),
        ):
            with self.subTest(change=change):
                response = self.client.post("/api/ledger/review/classify", json=body | change)
                self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(self.provider.calls, [])

    def test_history_search_sort_and_type_apply_before_pagination(self):
        self.upload(SHOP + CAFE + INCOME, classify="false")
        entries = self.client.get("/api/ledger/transactions").json()["entries"]
        shop = next(row for row in entries if row["namen"] == "SHOP")
        self.client.put(
            f"/api/ledger/transactions/{shop['id']}/name",
            json={
                "display_name": "Živila 100%_",
                "expected_revision": 0,
            },
        )
        url = "/api/ledger/transactions"
        for search in ("žIVILA", "100%_", "shop", "merchant"):
            with self.subTest(search=search):
                result = self.client.get(
                    url, params={"search": search, "direction": "expense"}
                ).json()
                self.assertEqual(result["total"], 1)
                self.assertEqual(result["entries"][0]["id"], shop["id"])
        result = self.client.get(
            url, params={"direction": "expense", "sort": "amount_desc", "limit": 1}
        ).json()
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["entries"][0]["namen"], "CAFE")
        next_page = self.client.get(
            url, params={"direction": "expense", "sort": "amount_desc", "limit": 1, "offset": 1}
        ).json()
        self.assertEqual(next_page["entries"][0]["id"], shop["id"])
        highest = self.client.get(url, params={"sort": "amount_desc"}).json()["entries"][0]
        self.assertEqual((highest["namen"], highest["amount"]), ("PAY", "1234567890.01"))
        self.assertEqual(self.client.get(url, params={"search": "' OR 1=1 --"}).json()["total"], 0)
        for params in ({"sort": "bad"}, {"search": "x" * 201}, {"direction": "all"}):
            self.assertEqual(self.client.get(url, params=params).status_code, 422)
        self.assertEqual(self.provider.calls, [])

    def test_review_group_and_member_sorting_preserves_full_group_scope(self):
        extra = SHOP.replace("22.04.2026", "25.04.2026").replace("0,29", "0,30")
        self.upload(SHOP + CAFE + INCOME + extra, classify="false")
        url = "/api/ledger/review/groups"
        baseline = self.client.get(url).json()["entries"]
        shop = next(group for group in baseline if group["namen"] == "SHOP")
        revisions = {group["id"]: group["revision"] for group in baseline}
        for sort, first in (
            ("date_desc", "SHOP"),
            ("date_asc", "SHOP"),
            ("amount_desc", "PAY"),
            ("amount_asc", "SHOP"),
        ):
            result = self.client.get(url, params={"sort": sort}).json()["entries"]
            self.assertEqual(result[0]["namen"], first)
            self.assertEqual({group["id"]: group["revision"] for group in result}, revisions)
        members_url = f"{url}/{shop['id']}/transactions"
        members = self.client.get(members_url, params={"sort": "amount_asc", "limit": 1}).json()
        self.assertEqual((members["total"], members["entries"][0]["amount"]), (2, "0.29"))
        transaction = members["entries"][0]
        self.client.put(
            f"/api/ledger/transactions/{transaction['id']}/name",
            json={
                "display_name": "Živila 100%_",
                "expected_revision": 0,
            },
        )
        filtered = self.client.get(url, params={"search": "žIVILA 100%_"}).json()
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["entries"][0]["count"], 2)
        subset = self.client.get(members_url, params={"search": "100%_", "sort": "date_asc"}).json()
        self.assertEqual(subset["total"], 1)
        self.assertEqual(subset["entries"][0]["id"], transaction["id"])
        self.assertEqual(self.client.get(members_url, params={"search": "PAY"}).json()["total"], 0)
        for endpoint in (url, members_url):
            self.assertEqual(self.client.get(endpoint, params={"sort": "bad"}).status_code, 422)
            self.assertEqual(
                self.client.get(endpoint, params={"search": "x" * 201}).status_code, 422
            )
        self.assertEqual(self.provider.calls, [])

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

    def test_history_shows_negative_debit_as_income_and_keeps_a_negative_credit(self):
        rows = SHOP.replace("0,29", "-0,29") + CAFE.replace(";;2,50", ";-2,50;")
        response = self.upload(rows, classify="false")
        self.assertEqual(response.status_code, 201, response.text)
        entries = self.client.get("/api/ledger/transactions").json()["entries"]
        self.assertEqual(
            {e["namen"]: (e["amount"], e["direction"]) for e in entries},
            {"SHOP": ("0.29", "income"), "CAFE": ("-2.50", "income")},
        )

    def test_blank_optional_model_configuration_uses_default_before_any_provider_call(self):
        with patch.dict("os.environ", {"OPENAI_MODEL": ""}):
            service = LedgerService(self.store)
        self.assertEqual(service.classifier.model, "gpt-6-luna")
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_empty_and_totals_cover_all_pages_without_ai(self):
        empty = self.client.get("/api/ledger/dashboard").json()
        self.assertEqual(
            (empty["income"], empty["expenses"], empty["categories"]), ("0.00", "0.00", [])
        )
        cache = CategoryCache(self.store.ledger.path)
        cache.confirm({"SHOP": "Groceries", "CAFE": "Cafés / bars", "PAY": "Groceries"})
        self.assertEqual(self.upload(SHOP + CAFE + INCOME, classify="false").status_code, 201)
        result = self.client.get("/api/ledger/dashboard?limit=1&offset=1").json()
        self.assertEqual((result["income"], result["expenses"]), ("1234567890.01", "2.79"))
        self.assertEqual(
            (result["transactions"]["total"], len(result["transactions"]["entries"])), (3, 1)
        )
        self.assertEqual(sum(c["count"] for c in result["categories"]), 3)
        category_id = next(
            c["category_id"] for c in result["categories"] if c["category_name"] == "Groceries"
        )
        selected = self.client.get(
            "/api/ledger/dashboard", params={"category_id": category_id}
        ).json()
        self.assertEqual((selected["income"], selected["expenses"]), ("1234567890.01", "0.29"))
        self.assertEqual(selected["transactions"]["total"], 2)
        for direction in ("income", "expense"):
            filtered = self.client.get(
                "/api/ledger/dashboard",
                params={"category_id": category_id, "direction": direction},
            ).json()
            self.assertEqual(filtered["transactions"]["total"], 1)
            self.assertEqual(filtered["transactions"]["entries"][0]["direction"], direction)
        self.assertEqual(
            self.client.get("/api/ledger/dashboard?direction=invalid").status_code, 422
        )
        self.assertTrue(all(c["category_id"] == category_id for c in selected["categories"]))
        self.assertEqual(self.provider.calls, [])

    def test_history_filters_by_any_selected_category_or_untagged(self):
        CategoryCache(self.store.ledger.path).confirm({"SHOP": "Groceries", "CAFE": "Cafés / bars"})
        self.upload(SHOP + CAFE + INCOME, classify="false")
        ids = {
            c["category_name"]: c["category_id"]
            for c in self.client.get("/api/ledger/dashboard").json()["categories"]
        }
        url = "/api/ledger/transactions"

        def names(params):
            response = self.client.get(url, params=params)
            self.assertEqual(response.status_code, 200, response.text)
            page = response.json()
            self.assertEqual(page["total"], len(page["entries"]))
            return sorted(row["namen"] for row in page["entries"])

        self.assertEqual(names({"category_id": ids["Groceries"]}), ["SHOP"])
        both = [ids["Groceries"], ids["Cafés / bars"], ids["Groceries"]]
        self.assertEqual(names({"category_id": both}), ["CAFE", "SHOP"])
        self.assertEqual(names({"untagged": "true"}), ["PAY"])
        self.assertEqual(
            names({"category_id": ids["Groceries"], "untagged": "true"}), ["PAY", "SHOP"]
        )
        self.assertEqual(
            names({"category_id": both, "direction": "expense", "search": "cafe"}), ["CAFE"]
        )
        self.assertEqual(names({}), ["CAFE", "PAY", "SHOP"])
        self.assertEqual(self.client.get(url, params={"category_id": "foreign"}).status_code, 404)
        too_many = {"category_id": [ids["Groceries"]] * 101}
        self.assertEqual(self.client.get(url, params=too_many).status_code, 422)
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_inclusive_dates_unicode_literal_search_and_combined_filters(self):
        rows = SHOP.replace("SHOP", "Živila 100%_test") + CAFE + INCOME
        self.assertEqual(self.upload(rows, classify="false").status_code, 201)
        for search in ("ŽIVILA", "100%_", "merchant", "  živila  "):
            result = self.client.get("/api/ledger/dashboard", params={"search": search}).json()
            self.assertEqual(result["transactions"]["total"], 1, search)
            self.assertEqual(result["expenses"], "0.29")
        result = self.client.get("/api/ledger/dashboard", params={"search": "' OR 1=1 --"}).json()
        self.assertEqual(result["transactions"]["total"], 0)
        result = self.client.get(
            "/api/ledger/dashboard?date_from=2026-04-23&date_to=2026-04-23"
        ).json()
        self.assertEqual((result["income"], result["expenses"]), ("0.00", "2.50"))
        result = self.client.get(
            "/api/ledger/dashboard?date_from=2026-04-23&search=merchant"
        ).json()
        self.assertEqual(result["transactions"]["total"], 0)
        for params in (
            {"date_from": "2026-05-01", "date_to": "2026-04-01"},
            {"date_from": "bad"},
            {"limit": 101},
            {"offset": -1},
            {"search": "x" * 201},
            {"category_id": "x", "untagged": "true"},
        ):
            self.assertEqual(
                self.client.get("/api/ledger/dashboard", params=params).status_code, 422
            )
        self.assertEqual(
            self.client.get("/api/ledger/dashboard?category_id=foreign").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/ledger/dashboard?taxonomy_id=foreign").status_code, 404
        )
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_stale_tags_are_untagged_but_reviewed_unknown_stays_a_category(self):
        result = self.upload().json()
        self.store.clear_suggestions("local", result["status"]["taxonomy_id"])
        page = self.client.get("/api/ledger/dashboard?untagged=true").json()
        self.assertEqual(page["transactions"]["total"], 2)
        self.assertTrue(all(row["tag_stale"] for row in page["transactions"]["entries"]))
        self.assertEqual(
            page["categories"],
            [
                {
                    "category_id": None,
                    "category_name": "Untagged",
                    "direction": "expense",
                    "amount": "2.79",
                    "count": 2,
                }
            ],
        )
        CategoryCache(self.store.ledger.path).confirm({"SHOP": "Unknown"})
        self.client.post(
            f"/api/ledger/imports/{result['imported']['import_id']}/classify",
            json={"classify": False},
        )
        page = self.client.get("/api/ledger/dashboard").json()
        unknown = next(c for c in page["categories"] if c["category_name"] == "Unknown")
        selected = self.client.get(
            "/api/ledger/dashboard", params={"category_id": unknown["category_id"]}
        ).json()
        self.assertEqual(selected["expenses"], "0.29")
        self.assertTrue(selected["transactions"]["entries"][0]["tag"]["reviewed"])
        self.assertEqual(len(self.provider.calls), 1)

    def test_dashboard_exact_totals_can_exceed_sqlite_integer_range_and_preserve_signs(self):
        rows = SHOP.replace(";;0,29", ";-92233720368547758,08;") * 2
        self.assertEqual(self.upload(rows, classify="false").status_code, 201)
        result = self.client.get("/api/ledger/dashboard?limit=1").json()
        self.assertEqual(result["income"], "184467440737095516.16")
        self.assertEqual(result["categories"][0]["amount"], result["income"])
        self.assertEqual(result["transactions"]["entries"][0]["amount"], "-92233720368547758.08")
        self.assertEqual(result["transactions"]["entries"][0]["direction"], "income")
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_excludes_foreign_and_undated_records_from_date_ranges(self):
        self.assertEqual(self.upload(classify="false").status_code, 201)
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("INSERT INTO owners(id) VALUES ('other')")
            db.execute(
                "INSERT INTO accounts(id,owner_id,name,currency) VALUES ('foreign','other','Other','EUR')"
            )
            db.execute(
                "UPDATE transactions SET booking_date='2026-04-22',transaction_date=NULL WHERE namen='SHOP'"
            )
        import_csv(
            self.store.ledger, (HEADER + INCOME).encode(), owner_id="other", account_id="foreign"
        )
        result = self.client.get("/api/ledger/dashboard").json()
        self.assertEqual((result["income"], result["expenses"]), ("0.00", "2.79"))
        self.assertEqual(result["transactions"]["total"], 2)
        result = self.client.get("/api/ledger/dashboard?date_to=2026-04-24").json()
        self.assertEqual(result["expenses"], "2.50")
        self.assertEqual(result["transactions"]["total"], 1)
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_categories_sort_by_exact_amount_descending_with_stable_ties(self):
        CategoryCache(self.store.ledger.path).confirm(
            {
                "SHOP": "Groceries",
                "CAFE": "Cafés / bars",
                "PAY": "Income",
                "FEE": "Bank fees",
                "CLOTHES": "Clothing / shoes",
                "MEAL": "Restaurants",
            }
        )
        rows = (
            SHOP.replace("0,29", "90071992547409,91")
            + CAFE.replace("2,50", "90071992547409,92")
            + INCOME
            + SHOP.replace("SHOP", "FEE").replace("0,29", "10,00")
            + SHOP.replace("SHOP", "CLOTHES").replace("0,29", "10,00")
            + SHOP.replace("SHOP", "MEAL").replace("0,29", "9,99")
        )
        self.assertEqual(self.upload(rows, classify="false").status_code, 201)
        expected = [
            ("Cafés / bars", "90071992547409.92"),
            ("Groceries", "90071992547409.91"),
            ("Income", "1234567890.01"),
            ("Bank fees", "10.00"),
            ("Clothing / shoes", "10.00"),
            ("Restaurants", "9.99"),
        ]
        for params in ({}, {"search": "merchant"}):
            result = self.client.get("/api/ledger/dashboard", params=params).json()
            categories = [(c["category_name"], c["amount"]) for c in result["categories"]]
            self.assertEqual(
                categories,
                expected
                if not params
                else [item for item in expected if item[0] not in {"Cafés / bars", "Income"}],
            )
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_transaction_sort_is_exact_stable_and_applied_before_pagination(self):
        rows = (
            SHOP
            + CAFE
            + INCOME
            + SHOP.replace("SHOP", "TIED SHOP")
            + CAFE.replace("CAFE", "LARGE A").replace("2,50", "90071992547409,91")
            + CAFE.replace("CAFE", "LARGE B").replace("2,50", "90071992547409,92")
            + SHOP.replace("SHOP", "NEGATIVE").replace(";;0,29", ";-92233720368547758,08;")
        )
        self.assertEqual(self.upload(rows, classify="false").status_code, 201)
        original = self.client.get("/api/ledger/transactions").json()["entries"]
        baseline = self.client.get("/api/ledger/dashboard").json()
        for sort in ("date_desc", "date_asc", "amount_desc", "amount_asc"):
            with self.subTest(sort=sort):
                expected = sorted(
                    original,
                    key=(lambda entry: entry["transaction_date"])
                    if sort.startswith("date")
                    else (lambda entry: int(entry["amount"].replace(".", ""))),
                    reverse=sort.endswith("desc"),
                )
                actual = []
                for offset in range(0, len(original), 2):
                    response = self.client.get(
                        "/api/ledger/dashboard", params={"sort": sort, "limit": 2, "offset": offset}
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    result = response.json()
                    actual.extend(result["transactions"]["entries"])
                    for field in ("income", "expenses", "categories"):
                        self.assertEqual(result[field], baseline[field])
                self.assertEqual(
                    [entry["id"] for entry in actual], [entry["id"] for entry in expected]
                )
        result = self.client.get(
            "/api/ledger/dashboard",
            params={
                "sort": "amount_asc",
                "search": "merchant",
                "date_to": "2026-04-22",
                "untagged": "true",
            },
        ).json()
        self.assertEqual(
            [entry["amount"] for entry in result["transactions"]["entries"]],
            ["-92233720368547758.08", "0.29", "0.29"],
        )
        for sort in ("invalid", "amount_minor DESC; DROP TABLE transactions"):
            self.assertEqual(
                self.client.get("/api/ledger/dashboard", params={"sort": sort}).status_code, 422
            )
        self.assertEqual(self.count("transactions"), len(original))
        self.assertEqual(self.provider.calls, [])

    def test_dashboard_date_sorts_leave_undated_transactions_last(self):
        self.assertEqual(self.upload(classify="false").status_code, 201)
        with closing(self.store.ledger.connect()) as db, db:
            db.execute(
                "UPDATE transactions SET booking_date='2026-04-22',transaction_date=NULL WHERE namen='SHOP'"
            )
        for sort in ("date_asc", "date_desc"):
            result = self.client.get("/api/ledger/dashboard", params={"sort": sort}).json()
            self.assertEqual(
                [entry["namen"] for entry in result["transactions"]["entries"]], ["CAFE", "SHOP"]
            )
        self.assertEqual(self.provider.calls, [])
