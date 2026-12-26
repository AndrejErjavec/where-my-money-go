import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ledger import LedgerStore
from app.ledger_api import get_ledger_service
from app.ledger_models import LedgerNotFound
from app.ledger_service import LedgerService
from app.main import app
from app.migrations.runner import MIGRATIONS
from app.tag_store import TagStore
from app.transfer_store import TransferStore
from tests.old_schema import writable_by_current_code
from tests.test_ledger_api import CAFE, HEADER, INCOME, SHOP, Provider


class TransferTests(unittest.TestCase):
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
        self.raw = (HEADER + SHOP + CAFE + INCOME).encode()
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        self.entries = {
            row["namen"]: row
            for row in self.client.get("/api/ledger/transactions").json()["entries"]
        }

    def upload(self):
        return self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", self.raw, "text/csv")},
            data={"classify": "false"},
        )

    def mark(self, name="SHOP", value=True, revision=0):
        return self.client.put(
            f"/api/ledger/transactions/{self.entries[name]['id']}/transfer",
            json={"is_internal_transfer": value, "expected_revision": revision},
        )

    def undo(self, batch_id):
        return self.client.post(f"/api/ledger/transfer-changes/{batch_id}/undo")

    def test_both_directions_excluded_from_totals_and_charts_but_still_listed(self):
        self.assertEqual(self.mark().status_code, 200)
        self.assertEqual(self.mark("PAY").status_code, 200)
        result = self.client.get("/api/ledger/dashboard").json()
        self.assertEqual((result["income"], result["expenses"]), ("0.00", "2.50"))
        self.assertEqual(result["transactions"]["total"], 3)
        self.assertEqual(sum(c["count"] for c in result["categories"]), 1)
        self.assertEqual(result["categories"][0]["amount"], "2.50")
        result = self.client.get("/api/ledger/dashboard?search=shop&limit=1").json()
        self.assertEqual(result["expenses"], "0.00")
        self.assertTrue(result["transactions"]["entries"][0]["is_internal_transfer"])
        self.mark("CAFE")
        result = self.client.get("/api/ledger/dashboard").json()
        self.assertEqual(
            (result["income"], result["expenses"], result["categories"]), ("0.00", "0.00", [])
        )
        self.assertEqual(result["transactions"]["total"], 3)

    def test_marker_survives_restart_reimport_and_tag_resolution_without_ai(self):
        before = self.entries["SHOP"]
        response = self.mark().json()
        self.assertEqual(response["transfer_revision"], 1)
        self.assertTrue(self.upload().json()["imported"]["already_imported"])
        reopened = LedgerService(TagStore(self.path), self.provider)
        snapshot = reopened.taxonomy(None)
        reopened.store.resolve_transactions(
            "local", snapshot.id, [before["id"]], reopened.classifier
        )
        after = next(row for row in reopened.history().entries if row.id == before["id"])
        self.assertTrue(after.is_internal_transfer)
        self.assertEqual(after.transfer_revision, 1)
        for field in ("amount", "direction", "namen", "counterparty", "account_id"):
            self.assertEqual(getattr(after, field), before[field])
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.mark(value=False, revision=1).status_code, 200)
        self.assertEqual(self.client.get("/api/ledger/dashboard").json()["expenses"], "2.79")

    def test_conflicts_idempotent_retry_and_safe_undo(self):
        change = self.mark().json()
        self.assertEqual(self.mark().status_code, 409)
        noop = self.mark(revision=1).json()
        self.assertIsNone(noop["batch_id"])
        self.assertEqual(noop["transfer_revision"], 1)
        undo = self.undo(change["batch_id"])
        self.assertEqual(undo.status_code, 200)
        self.assertFalse(undo.json()["is_internal_transfer"])
        self.assertEqual(undo.json()["transfer_revision"], 2)
        self.assertEqual(self.undo(change["batch_id"]).status_code, 409)
        latest = self.mark(revision=2).json()
        self.mark(value=False, revision=3)
        self.assertEqual(self.undo(latest["batch_id"]).status_code, 409)
        with closing(self.store.ledger.connect()) as db:
            changes = db.execute("SELECT * FROM transfer_changes ORDER BY revision").fetchall()
            self.assertEqual(len(changes), 4)
            self.assertEqual(changes[1]["undo_of"], change["batch_id"])

    def test_input_validation_and_owner_isolation(self):
        url = f"/api/ledger/transactions/{self.entries['SHOP']['id']}/transfer"
        for payload in (
            {"is_internal_transfer": "true", "expected_revision": 0},
            {"is_internal_transfer": True, "expected_revision": -1},
            {"is_internal_transfer": True, "expected_revision": False},
            {"is_internal_transfer": True, "expected_revision": 0, "owner_id": "other"},
        ):
            self.assertEqual(self.client.put(url, json=payload).status_code, 422)
        self.assertEqual(
            self.client.put(
                "/api/ledger/transactions/missing/transfer",
                json={
                    "is_internal_transfer": True,
                    "expected_revision": 0,
                },
            ).status_code,
            404,
        )
        change = self.mark().json()
        adapter = TransferStore(self.store.ledger)
        with self.assertRaises(LedgerNotFound):
            adapter.set_transfer("other-owner", self.entries["SHOP"]["id"], False, 1)
        with self.assertRaises(LedgerNotFound):
            adapter.undo("other-owner", change["batch_id"])
        self.assertEqual(self.undo("missing").status_code, 404)

    def test_audit_failure_rolls_back_marker_and_revision(self):
        with closing(self.store.ledger.connect()) as db:
            db.execute("""CREATE TRIGGER synthetic_failure BEFORE INSERT ON transfer_changes
                BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        self.assertEqual(self.mark().status_code, 503)
        row = next(row for row in self.service.history().entries if row.namen == "SHOP")
        self.assertFalse(row.is_internal_transfer)
        self.assertEqual(row.transfer_revision, 0)

    def test_migration_preserves_existing_data_and_has_checked_defaults(self):
        old_path = self.path.parent / "old.sqlite3"
        # This historical database predates both transfer storage and review history.
        with patch.dict(MIGRATIONS, ledger=MIGRATIONS["ledger"][:2], tags=MIGRATIONS["tags"][:2]):
            old = TagStore(old_path)
            old_service = LedgerService(old, self.provider)
            with writable_by_current_code(old.ledger):
                old_service.upload(self.raw, classify=False)
        with closing(old.ledger.connect()) as db:
            tables = ("transactions", "import_rows", "imports", "transaction_tags", "categories")
            originals = {
                table: [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
                for table in tables
            }
        migrated = LedgerStore(old_path)
        with closing(migrated.connect()) as db:
            for table in tables:
                rows = [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
                if table == "transactions":
                    for row in rows:
                        self.assertEqual(row.pop("is_internal_transfer"), 0)
                        self.assertEqual(row.pop("transfer_revision"), 0)
                        self.assertIsNone(row.pop("display_name"))
                        self.assertEqual(row.pop("name_revision"), 0)
                        self.assertEqual(row.pop("source"), "imported")
                        self.assertIsNone(row.pop("deleted_at"))
                        self.assertEqual(row.pop("returns_revision"), 0)
                self.assertEqual(rows, originals[table])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            for assignment in ("is_internal_transfer=2", "transfer_revision=-1"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(f"UPDATE transactions SET {assignment}")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM transfer_changes").fetchone()[0], 0)
