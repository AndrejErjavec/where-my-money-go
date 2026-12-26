import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.tag_store import TagStore
from tests.test_ledger_api import CAFE, HEADER, SHOP, Provider

PER_TRANSACTION = (
    "transactions",
    "import_rows",
    "transaction_tags",
    "transfer_changes",
    "ledger_review_changes",
)


class TransactionDeletionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "synthetic.sqlite3"
        self.store = TagStore(self.path)
        self.provider = Provider()
        self.service = LedgerService(self.store, self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def upload(self, rows, name="synthetic.csv"):
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": (name, (HEADER + rows).encode(), "text/csv")},
            data={"classify": "false"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        return response.json()["imported"]

    def entries(self):
        return self.client.get("/api/ledger/transactions").json()["entries"]

    def entry(self, namen):
        return next(e for e in self.entries() if e["namen"] == namen)

    def delete(self, entry):
        return self.client.delete(f"/api/ledger/transactions/{entry['id']}")

    def count(self, table, where="1=1", args=()):
        with closing(self.store.ledger.connect()) as db:
            return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]

    def group(self, namen):
        groups = self.client.get("/api/ledger/review/groups").json()
        return groups["taxonomy_version"], next(g for g in groups["entries"] if g["namen"] == namen)

    def categorize(self, namen, category):
        version, group = self.group(namen)
        return self.client.post(
            "/api/ledger/review/changes",
            json={
                "taxonomy_version": version,
                "edits": [{"id": group["id"], "revision": group["revision"], "category": category}],
            },
        )

    def test_deleting_an_imported_transaction_removes_everything_but_category_memory(self):
        self.upload(SHOP + CAFE)
        shop = self.entry("SHOP")
        marked = self.client.put(
            f"/api/ledger/transactions/{shop['id']}/transfer",
            json={"is_internal_transfer": True, "expected_revision": 0},
        )
        self.assertEqual(marked.status_code, 200, marked.text)
        self.client.post(
            f"/api/ledger/transfer-changes/{marked.json()['batch_id']}/undo"
        ).raise_for_status()
        self.assertEqual(self.categorize("SHOP", "Bank fees").status_code, 200)
        before = {t: self.count(t) for t in PER_TRANSACTION}
        rules = self.count("review_rules")
        self.assertGreater(self.count("transfer_changes"), 1)

        self.assertEqual(self.delete(shop).status_code, 204)

        self.assertEqual([e["namen"] for e in self.entries()], ["CAFE"])
        self.assertEqual(self.count("transactions", "id=?", (shop["id"],)), 0)
        for table in PER_TRANSACTION[1:]:
            self.assertEqual(self.count(table, "transaction_id=?", (shop["id"],)), 0, table)
        self.assertLess(self.count("transactions"), before["transactions"])
        self.assertEqual(self.count("review_rules"), rules)
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "2.50")
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.delete(shop).status_code, 404)

    def test_confirmed_rule_and_ai_suggestions_survive_and_still_apply(self):
        self.upload(SHOP)
        self.assertEqual(self.categorize("SHOP", "Bank fees").status_code, 200)
        with closing(self.store.ledger.connect()) as db:
            suggestions = db.execute("SELECT COUNT(*) FROM ai_suggestions").fetchone()[0]
        self.assertEqual(self.delete(self.entry("SHOP")).status_code, 204)
        self.assertEqual(self.count("ai_suggestions"), suggestions)
        # The same context imported later (a different file) resolves through the kept rule.
        again = self.upload(SHOP.replace("22.04", "21.04"), "other.csv")
        self.assertEqual(again["inserted_count"], 1)
        tag = self.entry("SHOP")["tag"]
        self.assertEqual((tag["category_name"], tag["source"]), ("Bank fees", "exact_rule"))
        self.assertEqual(self.provider.calls, [])

    def test_undo_skips_a_deleted_transaction_but_still_reverts_the_rest(self):
        self.upload(SHOP + SHOP.replace("22.04", "23.04"))
        version, group = self.group("SHOP")
        saved = self.client.post(
            "/api/ledger/review/changes",
            json={
                "taxonomy_version": version,
                "edits": [
                    {
                        "id": group["id"],
                        "revision": group["revision"],
                        "category": "Bank fees",
                        "transfers": [
                            {"transaction_id": e["id"], "value": True} for e in self.entries()
                        ],
                    }
                ],
            },
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        gone, kept = self.entries()
        self.assertEqual(self.delete(gone).status_code, 204)
        undone = self.client.post(f"/api/ledger/review/changes/{saved.json()['batch_id']}/undo")
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertFalse(self.entry("SHOP")["is_internal_transfer"])
        self.assertEqual(self.entry("SHOP")["id"], kept["id"])

    def test_a_deleted_imported_transaction_is_not_recreated_by_an_overlapping_export(self):
        self.upload(SHOP + CAFE)
        self.assertEqual(self.delete(self.entry("SHOP")).status_code, 204)
        self.assertEqual(self.count("deleted_transactions"), 1)
        overlap = self.upload(SHOP + CAFE + SHOP.replace("22.04", "20.04"), "overlap.csv")
        self.assertEqual(
            (overlap["inserted_count"], overlap["reused_count"], overlap["skipped_deleted_count"]),
            (1, 1, 1),
        )
        self.assertEqual(sorted(e["namen"] for e in self.entries()), ["CAFE", "SHOP"])
        self.assertEqual(self.entry("SHOP")["transaction_date"], "2026-04-20")
        # The same file again is the usual no-op and stays counted as such.
        self.assertTrue(self.upload(SHOP + CAFE + SHOP.replace("22.04", "20.04"), "o2.csv"))
        self.assertEqual(self.count("transactions"), 2)

    def test_deleting_one_of_two_identical_rows_keeps_the_other_and_one_tombstone(self):
        self.upload(SHOP + SHOP)
        first, second = self.entries()
        self.assertEqual(self.delete(first).status_code, 204)
        again = self.upload(SHOP + SHOP + CAFE, "again.csv")
        self.assertEqual(
            (again["inserted_count"], again["reused_count"], again["skipped_deleted_count"]),
            (1, 1, 1),
        )
        self.assertIn(second["id"], [e["id"] for e in self.entries()])
        self.assertEqual(sorted(e["namen"] for e in self.entries()), ["CAFE", "SHOP"])

    def test_deleting_a_manual_entry_removes_it_without_a_tombstone(self):
        body = {
            "id": "a" * 32,
            "account_id": "default",
            "date": "2026-04-22",
            "direction": "expense",
            "amount": "0.29",
            "namen": "SHOP",
            "counterparty": "Merchant",
        }
        self.upload(CAFE)
        self.assertEqual(self.client.post("/api/ledger/transactions", json=body).status_code, 201)
        self.assertEqual(
            self.client.delete(f"/api/ledger/transactions/{body['id']}").status_code, 204
        )
        self.assertEqual(self.count("transactions", "id=?", (body["id"],)), 0)
        self.assertEqual(self.count("deleted_transactions"), 0)
        imported = self.upload(SHOP, "later.csv")
        self.assertEqual((imported["inserted_count"], imported["skipped_deleted_count"]), (1, 0))

    def test_a_failed_delete_leaves_the_transaction_and_its_history_untouched(self):
        self.upload(SHOP)
        shop = self.entry("SHOP")
        self.assertEqual(self.categorize("SHOP", "Bank fees").status_code, 200)
        before = {t: self.count(t) for t in PER_TRANSACTION}
        with closing(self.store.ledger.connect()) as db:
            db.execute("""CREATE TRIGGER synthetic_failure BEFORE DELETE ON transactions
                BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.delete_transaction(shop["id"])
        self.assertEqual({t: self.count(t) for t in PER_TRANSACTION}, before)
        self.assertEqual(self.count("deleted_transactions"), 0)

    def test_upgrade_adds_the_tombstone_table_and_keeps_existing_data(self):
        old_path = self.path.parent / "old.sqlite3"
        old = TagStore(old_path)
        LedgerService(old, self.provider).upload((HEADER + SHOP).encode(), classify=False)
        with closing(old.ledger.connect()) as db, db:
            db.execute("DROP TABLE transaction_returns")
            db.execute("ALTER TABLE transactions DROP COLUMN returns_revision")
            db.execute("DROP TABLE deleted_transactions")
            db.execute("DELETE FROM schema_migrations WHERE component='ledger' AND version>=6")
            before = [tuple(r) for r in db.execute("SELECT * FROM transactions")]
        upgraded = TagStore(old_path)
        with closing(upgraded.ledger.connect()) as db:
            # The later returns column is added after the ones compared here, with its default.
            rows = [tuple(r) for r in db.execute("SELECT * FROM transactions")]
            self.assertEqual([r[:-1] for r in rows], before)
            self.assertEqual([r[-1] for r in rows], [0] * len(before))
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM deleted_transactions").fetchone()[0], 0
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
