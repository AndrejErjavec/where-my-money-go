import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.migrations.runner import MIGRATIONS
from app.tag_store import TagStore
from tests.old_schema import writable_by_current_code
from tests.test_ledger_api import HEADER, SHOP, Provider


class ManualTransactionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.sqlite3"
        self.store = TagStore(self.path)
        self.provider = Provider()
        self.service = LedgerService(self.store, self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.categories = {c.definition.name: c.id for c in self.service.taxonomy(None).categories}
        self.category = next(name for name in self.categories if name != "Unknown")

    def body(self, **changes):
        return {
            "id": uuid4().hex,
            "account_id": "default",
            "date": "2026-04-22",
            "direction": "expense",
            "amount": "0.29",
            "namen": "SHOP",
            "counterparty": "Merchant",
            **changes,
        }

    def add(self, **changes):
        return self.client.post("/api/ledger/transactions", json=self.body(**changes))

    def preview(self, **changes):
        body = {"namen": "SHOP", "direction": "expense", "counterparty": "Merchant", **changes}
        return self.client.post("/api/ledger/transactions/preview", json=body).json()

    def upload(self):
        return self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", (HEADER + SHOP).encode(), "text/csv")},
            data={"classify": "false"},
        )

    def history(self, **params):
        return self.client.get("/api/ledger/transactions", params=params).json()

    def count(self, table):
        with closing(self.store.ledger.connect()) as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_creates_exact_amount_with_transfer_marker_and_no_ai_call(self):
        response = self.add(amount="1234567.8", is_internal_transfer=True, counterparty=None)
        self.assertEqual(response.status_code, 201, response.text)
        saved = response.json()
        self.assertEqual(
            (saved["source"], saved["amount"], saved["transaction_date"], saved["counterparty"]),
            ("manual", "1234567.80", "2026-04-22", None),
        )
        self.assertTrue(saved["is_internal_transfer"])
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "0.00")
        self.assertEqual(self.provider.calls, [])

    def test_invalid_values_save_nothing(self):
        for changes in (
            {"amount": "0"},
            {"amount": "-1"},
            {"amount": "1.234"},
            {"amount": 1.5},
            {"namen": "   "},
            {"namen": "two\nlines"},
            {"date": "2026-02-30"},
            {"direction": "other"},
        ):
            self.assertEqual(self.add(**changes).status_code, 422, changes)
        self.assertEqual(self.add(account_id="missing").status_code, 404)
        self.assertEqual(self.add(category_id="missing").status_code, 404)
        self.assertEqual(self.count("transactions"), 0)

    def test_retry_writes_once_and_changed_retry_conflicts(self):
        body = self.body(category_id=self.categories[self.category])
        first = self.client.post("/api/ledger/transactions", json=body)
        again = self.client.post("/api/ledger/transactions", json=body)
        self.assertEqual((first.status_code, again.status_code), (201, 200), again.text)
        self.assertEqual(self.count("transactions"), 1)
        self.assertEqual(self.count("ledger_review_batches"), 1)
        changed = self.client.post("/api/ledger/transactions", json={**body, "amount": "5"})
        self.assertEqual(changed.status_code, 409)

    def test_category_applies_to_matching_context_and_rejects_a_stale_preview(self):
        self.upload()
        preview = self.preview()
        self.assertEqual(preview["count"], 1)
        category_id = self.categories[self.category]
        self.assertEqual(self.add(category_id=category_id).status_code, 409)
        self.assertEqual(self.count("transactions"), 1)
        saved = self.add(category_id=category_id, context_revision=preview["revision"])
        self.assertEqual(saved.status_code, 201, saved.text)
        tags = [entry["tag"] for entry in self.history()["entries"]]
        self.assertEqual([tag["category_name"] for tag in tags], [self.category] * 2)
        self.assertEqual({tag["source"] for tag in tags}, {"exact_rule"})

    def test_failed_category_save_rolls_back_the_transaction(self):
        with closing(self.store.ledger.connect()) as db:
            self.service.review()
            db.execute("""CREATE TRIGGER synthetic_failure BEFORE INSERT ON ledger_review_batches
                BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        self.assertEqual(self.add(category_id=self.categories[self.category]).status_code, 503)
        self.assertEqual(self.count("transactions"), 0)
        self.assertEqual(self.count("review_rules"), 0)

    def test_import_always_writes_its_row_beside_an_identical_manual_entry(self):
        self.assertEqual(self.add().status_code, 201)
        imported = self.upload().json()["imported"]
        self.assertEqual((imported["inserted_count"], imported["reused_count"]), (1, 0))
        sources = sorted(entry["source"] for entry in self.history()["entries"])
        self.assertEqual(sources, ["imported", "manual"])

    def test_source_filter_covers_history_dashboard_and_review(self):
        self.upload()
        manual = self.add(namen="CASH").json()["id"]
        self.assertEqual([e["id"] for e in self.history(source="manual")["entries"]], [manual])
        self.assertEqual(self.history(source="imported")["total"], 1)
        dashboard = self.client.get("/api/ledger/dashboard", params={"source": "manual"}).json()
        self.assertEqual((dashboard["expenses"], dashboard["transactions"]["total"]), ("0.29", 1))
        groups = self.client.get("/api/ledger/review/groups", params={"source": "manual"}).json()
        self.assertEqual([g["namen"] for g in groups["entries"]], ["CASH"])
        members = f"/api/ledger/review/groups/{groups['entries'][0]['id']}/transactions"
        self.assertEqual(self.client.get(members, params={"source": "imported"}).json()["total"], 0)
        self.assertEqual(self.client.get(members, params={"source": "manual"}).json()["total"], 1)

    def test_delete_hides_a_manual_entry_everywhere_and_keeps_the_row(self):
        self.upload()
        imported = self.history()["entries"][0]["id"]
        manual = self.add().json()["id"]
        url = f"/api/ledger/transactions/{manual}"
        self.assertEqual(
            self.client.delete(f"/api/ledger/transactions/{imported}").status_code, 409
        )
        self.assertEqual(self.client.delete("/api/ledger/transactions/missing").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual([e["id"] for e in self.history()["entries"]], [imported])
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "0.29")
        self.assertEqual(
            self.client.get("/api/ledger/review/groups").json()["entries"][0]["count"], 1
        )
        self.assertEqual(self.preview()["count"], 1)
        name = {"display_name": "x", "expected_revision": 0}
        self.assertEqual(self.client.put(f"{url}/name", json=name).status_code, 404)
        transfer = {"is_internal_transfer": True, "expected_revision": 0}
        self.assertEqual(self.client.put(f"{url}/transfer", json=transfer).status_code, 404)
        self.assertEqual(self.client.get(f"{url}/category-context").status_code, 404)
        self.assertEqual(self.count("transactions"), 2)

    def test_upgrade_marks_existing_transactions_as_imported(self):
        old_path = self.path.parent / "old.sqlite3"
        with patch.dict(MIGRATIONS, ledger=MIGRATIONS["ledger"][:4]):
            old = TagStore(old_path)
            with writable_by_current_code(old.ledger):
                LedgerService(old, self.provider).upload((HEADER + SHOP).encode(), classify=False)
        with closing(old.ledger.connect()) as db:
            before = dict(db.execute("SELECT * FROM transactions").fetchone())
        upgraded = TagStore(old_path)
        with closing(upgraded.ledger.connect()) as db:
            row = dict(db.execute("SELECT * FROM transactions").fetchone())
            self.assertEqual(row.pop("source"), "imported")
            self.assertIsNone(row.pop("deleted_at"))
            self.assertEqual(row, before)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE transactions SET source=' '")


if __name__ == "__main__":
    unittest.main()
