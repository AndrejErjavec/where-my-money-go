import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import OpenAI

from app.ai_provider import LedgerAIProvider
from app.cache import CategoryCache, description_key
from app.categorizer import PROMPT_VERSION, CategorizationError
from app.classification_service import classify_transactions
from app.import_service import import_csv
from app.review import ReviewStore, group_id
from app.tag_store import TagStore
from app.taxonomy import CategoryDefinition, CategoryDraft, ClassifierVersion

CLASSIFIER = ClassifierVersion("synthetic-model", PROMPT_VERSION)
HEADER = "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"
ROWS = (
    "TEST-ACCOUNT;1.4.2026;;1;SHOP;EUR;Alice\n"
    "TEST-ACCOUNT;2.4.2026;;2; shop ;EUR;Bob\n"
    "TEST-ACCOUNT;3.4.2026;;3;CAFE;EUR;Cafe\n"
    "TEST-ACCOUNT;4.4.2026;;4;OPAQUE;EUR;\n"
    "TEST-ACCOUNT;5.4.2026;5;;SHOP;EUR;Employer\n"
)


class StubProvider:
    classifier = CLASSIFIER

    def __init__(self, *, fail_on=None, callback=None, category="Food"):
        self.calls = []
        self.fail_on = fail_on
        self.callback = callback
        self.category = category

    def classify_batch(self, descriptions, categories, usage):
        self.calls.append(list(descriptions))
        usage.api_calls += 1
        if self.callback:
            self.callback()
        if len(self.calls) == self.fail_on:
            raise CategorizationError("Synthetic provider failure")
        usage.input_tokens += 10
        usage.output_tokens += 5
        usage.total_tokens += 15
        return {description: self.category for description in descriptions}


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "ledger.sqlite3"
        self.store = TagStore(self.path)
        self.snapshot = self.store.create_taxonomy(
            "local",
            "Main",
            [
                CategoryDraft(CategoryDefinition("Food", "Food purchases")),
                CategoryDraft(CategoryDefinition("Travel", "Transport")),
            ],
        )
        self.cache = CategoryCache(self.path)
        self.review = ReviewStore(self.cache)
        raw = (HEADER + ROWS).encode()
        import_csv(self.store.ledger, raw, owner_id="local", account_id="default")
        self.review.import_csv(raw, "synthetic.csv")
        with closing(self.store.ledger.connect()) as db:
            self.ids = [
                row[0]
                for row in db.execute("SELECT id FROM transactions ORDER BY transaction_date")
            ]

    def classify(self, provider, **options):
        return classify_transactions(
            self.store, "local", self.snapshot.id, self.ids, provider=provider, **options
        )

    def financial_snapshot(self):
        with closing(self.store.ledger.connect()) as db:
            return {
                table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in ("transactions", "imports", "import_rows", "review_observations")
            }

    def test_deduplicates_normalized_descriptions_and_preserves_financial_data(self):
        before = self.financial_snapshot()
        provider = StubProvider()
        result = self.classify(provider)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.descriptions_sent, 3)
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(
            {description_key(name) for name in provider.calls[0]}, {"shop", "cafe", "opaque"}
        )
        self.assertEqual(len(result.tags), 5)
        self.assertTrue(all(tag.decision.category == "Food" for tag in result.tags))
        self.assertEqual(result.usage.total_tokens, 15)
        self.assertEqual(self.financial_snapshot(), before)

    def test_covered_rows_never_construct_default_provider(self):
        self.cache.confirm({"SHOP": "Unknown"})
        self.store.store_suggestions(
            "local", self.snapshot.id, {"CAFE": "Food", "OPAQUE": "Unknown"}, CLASSIFIER
        )
        with patch(
            "app.ai_provider.LedgerAIProvider",
            side_effect=AssertionError("Must not initialize provider"),
        ) as factory:
            result = classify_transactions(
                self.store, "local", self.snapshot.id, self.ids, model=CLASSIFIER.model
            )
        factory.assert_not_called()
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.usage.api_calls, 0)
        self.assertEqual(result.estimated_cost_usd, 0)
        self.assertTrue(all(not tag.needs_classification for tag in result.tags))

    def test_partial_failure_checkpoints_and_retry_after_restart_skips_successes(self):
        before = self.financial_snapshot()
        first = StubProvider(fail_on=2)
        failed = self.classify(first, batch_size=1)
        self.assertEqual(failed.status, "failed")
        self.assertEqual(failed.usage.api_calls, 2)
        self.assertEqual(failed.descriptions_sent, 2)
        self.store = TagStore(self.path)
        retry = StubProvider()
        completed = self.classify(retry)
        self.assertEqual(completed.status, "completed")
        self.assertEqual({description_key(name) for name in retry.calls[0]}, {"cafe", "opaque"})
        self.assertEqual(self.financial_snapshot(), before)

    def test_call_budget_returns_partial_without_automatic_retry(self):
        provider = StubProvider()
        partial = self.classify(provider, batch_size=1, max_batches=1)
        self.assertEqual(partial.status, "partial")
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(sum(tag.needs_classification for tag in partial.tags), 2)
        self.assertEqual(self.classify(StubProvider()).status, "completed")

    def test_ai_unknown_is_cached_and_not_repeated(self):
        first = self.classify(StubProvider(category="Unknown"))
        self.assertEqual(first.status, "completed")
        self.assertTrue(
            all(not tag.decision.reviewed and not tag.needs_classification for tag in first.tags)
        )
        retry = StubProvider(fail_on=1)
        self.assertEqual(self.classify(retry).status, "completed")
        self.assertEqual(retry.calls, [])

    def test_human_decisions_made_during_provider_call_win(self):
        def human_edit():
            self.review.save(
                [
                    dict(
                        id=group_id("SHOP", "expense", "Alice"),
                        category="Unknown",
                        reviewed=True,
                        revision=0,
                    )
                ],
                {"Unknown"},
            )
            self.cache.confirm({"SHOP": "Travel"})

        result = self.classify(StubProvider(callback=human_edit))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.tags[0].decision.category, "Unknown")
        self.assertEqual(result.tags[0].decision.source, "exact_rule")
        self.assertTrue(result.tags[0].decision.reviewed)
        self.assertEqual(result.tags[1].decision.category, "Travel")
        self.assertEqual(result.tags[4].decision.category, "Travel")

    def test_taxonomy_change_stops_late_application_but_retains_valid_original_cache(self):
        def change_taxonomy():
            self.store.revise_taxonomy(
                "local",
                self.snapshot.taxonomy_id,
                1,
                [
                    CategoryDraft(CategoryDefinition("Food", "New guidance")),
                    CategoryDraft(CategoryDefinition("Travel", "Transport")),
                ],
            )

        result = self.classify(StubProvider(callback=change_taxonomy))
        self.assertEqual(result.status, "taxonomy_changed")
        self.assertEqual(result.tags, ())
        self.assertTrue(
            self.store.lookup_suggestions("local", self.snapshot.id, ["SHOP"], CLASSIFIER)
        )
        current = self.store.current_taxonomy("local", self.snapshot.taxonomy_id)
        self.assertEqual(
            self.store.lookup_suggestions("local", current.id, ["SHOP"], CLASSIFIER), {}
        )
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(
                {row[0] for row in db.execute("SELECT source FROM transaction_tags")}, {"unknown"}
            )

    def test_newer_tag_revisions_are_not_overwritten_by_late_response(self):
        newer = ClassifierVersion("newer-model", PROMPT_VERSION)

        def change_tags():
            self.store.store_suggestions("local", self.snapshot.id, {"SHOP": "Travel"}, newer)
            self.store.resolve_transactions("local", self.snapshot.id, self.ids[:1], newer)

        result = self.classify(StubProvider(callback=change_tags))
        self.assertEqual(result.status, "conflict")
        self.assertEqual(result.tags, ())
        with closing(self.store.ledger.connect()) as db:
            tag = db.execute(
                "SELECT model,revision FROM transaction_tags WHERE transaction_id=?", (self.ids[0],)
            ).fetchone()
            self.assertEqual(tuple(tag), ("newer-model", 2))
        self.assertTrue(
            self.store.lookup_suggestions("local", self.snapshot.id, ["SHOP"], CLASSIFIER)
        )

    def test_provider_failure_is_logged_without_payload_or_provider_text(self):
        class Rejected(Exception):
            status_code = 401

        class AuthFailingProvider(StubProvider):
            def classify_batch(self, descriptions, categories, usage):
                usage.api_calls += 1
                try:
                    raise Rejected("sk-secret echoed CAFE")
                except Rejected as exc:
                    raise CategorizationError("The AI categorization request failed.") from exc

        with self.assertLogs("app.classification_service", "WARNING") as logs:
            result = self.classify(AuthFailingProvider())
        self.assertEqual(result.status, "failed")
        line = logs.output[0]
        self.assertIn("CategorizationError", line)
        self.assertIn("cause=Rejected status=401", line)
        for leaked in ("sk-secret", "CAFE", "SHOP", "OPAQUE"):
            self.assertNotIn(leaked, line)

    def test_invalid_response_batches_are_not_cached(self):
        result = self.classify(StubProvider(category="Invented"))
        self.assertEqual(result.status, "failed")
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ai_suggestions").fetchone()[0], 0)
        self.assertTrue(all(tag.needs_classification for tag in result.tags))

    def test_assignment_storage_failure_retains_checkpoint_for_cache_only_retry(self):
        with closing(self.store.ledger.connect()) as db:
            db.execute("""CREATE TRIGGER fail_ai_tag BEFORE UPDATE ON transaction_tags
            WHEN NEW.source='ai' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.classify(StubProvider())
        with closing(self.store.ledger.connect()) as db:
            db.execute("DROP TRIGGER fail_ai_tag")
        retry = StubProvider(fail_on=1)
        self.assertEqual(self.classify(retry).status, "completed")
        self.assertEqual(retry.calls, [])

    def test_invalid_scope_stale_version_and_limits_make_no_requests(self):
        provider = StubProvider()
        for options in (dict(batch_size=0), dict(max_batches=15), dict(model="different")):
            with self.assertRaises(ValueError):
                self.classify(provider, **options)
        with self.assertRaises(ValueError):
            classify_transactions(
                self.store, "other", self.snapshot.id, self.ids, provider=provider
            )
        self.store.revise_taxonomy(
            "local",
            self.snapshot.taxonomy_id,
            1,
            [
                CategoryDraft(CategoryDefinition("Food", "Changed")),
                CategoryDraft(CategoryDefinition("Travel", "Transport")),
            ],
        )
        self.assertEqual(self.classify(provider).status, "taxonomy_changed")
        self.assertEqual(provider.calls, [])

    def test_real_sdk_stub_observes_privacy_boundary_timeout_and_no_retry(self):
        requests = []

        def handler(request):
            requests.append(request)
            body = json.loads(request.content)
            items = json.loads(body["input"])["items"]
            self.assertTrue(all(set(item) == {"id", "namen"} for item in items))
            self.assertEqual({item["id"] for item in items}, {"0", "1", "2"})
            self.assertNotIn("TEST-ACCOUNT", body["input"])
            self.assertNotIn("Alice", body["input"])
            self.assertNotIn("2026", body["input"])
            self.assertFalse(body["store"])
            self.assertTrue(all(value == 30 for value in request.extensions["timeout"].values()))
            text = json.dumps({"items": [dict(id=item["id"], category="Food") for item in items]})
            return httpx.Response(
                200,
                headers={"x-request-id": "req_synthetic"},
                json=dict(
                    id="resp_synthetic",
                    object="response",
                    created_at=0,
                    model="synthetic-model",
                    status="completed",
                    output=[
                        dict(
                            id="msg_synthetic",
                            type="message",
                            role="assistant",
                            status="completed",
                            content=[dict(type="output_text", text=text, annotations=[])],
                        )
                    ],
                    usage=dict(input_tokens=10, output_tokens=5, total_tokens=15),
                ),
            )

        with OpenAI(
            api_key="placeholder",
            base_url="http://provider.invalid/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        ) as client:
            result = self.classify(LedgerAIProvider(CLASSIFIER.model, client=client))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.usage.api_calls, 1)
        self.assertEqual(len(requests), 1)
        trace = result.provider_responses[0]
        self.assertEqual((trace.response_id, trace.request_id), ("resp_synthetic", "req_synthetic"))
        self.assertEqual({item.category for item in trace.items}, {"Food"})

    def test_sdk_retryable_failure_is_attempted_once_and_leaves_import_intact(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(
                429,
                headers={"x-request-id": "req_limit"},
                json={"error": {"message": "sk-secret CAFE", "type": "rate_limit_error"}},
            )

        before = self.financial_snapshot()
        with OpenAI(
            api_key="placeholder",
            base_url="http://provider.invalid/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        ) as client:
            result = self.classify(LedgerAIProvider(CLASSIFIER.model, client=client))
        self.assertEqual(result.status, "failed")
        self.assertEqual(len(requests), 1)
        self.assertEqual(result.usage.api_calls, 1)
        self.assertEqual(self.financial_snapshot(), before)
        trace = result.provider_responses[0]
        self.assertEqual((trace.http_status, trace.request_id), (429, "req_limit"))
        self.assertEqual(trace.error_type, "RateLimitError")
        self.assertNotIn("sk-secret", str(trace))
        self.assertEqual(trace.items, ())

    def test_sdk_timeout_is_not_retried_and_does_not_claim_zero_cost(self):
        requests = []

        def handler(request):
            requests.append(request)
            raise httpx.ReadTimeout("Synthetic timeout", request=request)

        with OpenAI(
            api_key="placeholder",
            base_url="http://provider.invalid/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        ) as client:
            result = self.classify(LedgerAIProvider("gpt-6-luna", client=client))
        self.assertEqual(result.status, "failed")
        self.assertEqual(len(requests), 1)
        self.assertEqual(result.usage.api_calls, 1)
        self.assertIsNone(result.estimated_cost_usd)
