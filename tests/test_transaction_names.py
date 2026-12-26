import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ledger_api import get_ledger_service
from app.ledger_models import LedgerNotFound
from app.ledger_service import LedgerService
from app.main import app
from app.migrations.runner import MIGRATIONS
from app.tag_store import TagStore
from app.transaction_names import TransactionNames
from tests.old_schema import writable_by_current_code
from tests.test_ledger_api import CAFE, HEADER, SHOP, Provider


class TransactionNameTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "synthetic.sqlite3"
        self.provider = Provider()
        self.service = LedgerService(TagStore(self.path), self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.raw = (HEADER + SHOP + SHOP + CAFE).encode()
        self.imported = self.service.upload(self.raw, classify=False).imported
        self.before = next(e for e in self.service.history().entries if e.namen == "SHOP")
        self.url = f"/api/ledger/transactions/{self.before.id}/name"

    def rename(self, name="Weekly groceries", revision=0):
        return self.client.put(self.url, json={"display_name": name, "expected_revision": revision})

    def test_rename_restore_restart_and_no_matching_or_financial_changes(self):
        snapshot = self.service.taxonomy(None)
        groups_before = self.service.review().page(snapshot)
        response = self.rename("  Tedenski nakup živil  ")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["display_name"], "Tedenski nakup živil")
        reopened = LedgerService(TagStore(self.path), self.provider)
        reopened.retry(self.imported.import_id, classify=False)
        after = next(e for e in reopened.history().entries if e.id == self.before.id)
        self.assertEqual(after.display_name, "Tedenski nakup živil")
        self.assertEqual(after.name_revision, 1)
        unchanged = asdict(after)
        unchanged.update(display_name=None, name_revision=0)
        self.assertEqual(unchanged, asdict(self.before))
        self.assertEqual(reopened.review().page(snapshot), groups_before)
        # Same context has another legitimate transaction; only one gets renamed.
        self.assertEqual(sum(e.display_name is not None for e in reopened.history().entries), 1)
        self.assertTrue(reopened.upload(self.raw, classify=False).imported.already_imported)
        overlap = reopened.upload((HEADER + CAFE + SHOP + SHOP).encode(), classify=False).imported
        self.assertEqual(overlap.status, "completed")
        self.assertEqual((overlap.inserted_count, overlap.reused_count), (0, 3))
        linked = reopened.history(import_id=overlap.import_id).entries
        self.assertIn(self.before.id, [entry.id for entry in linked])
        self.assertEqual(
            next(entry for entry in linked if entry.id == self.before.id).display_name,
            "Tedenski nakup živil",
        )
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.rename(None, 1).status_code, 200)
        restored = next(e for e in reopened.history().entries if e.id == self.before.id)
        self.assertIsNone(restored.display_name)
        self.assertEqual(restored.namen, self.before.namen)
        self.assertEqual(restored.name_revision, 2)

    def test_ai_and_future_imports_use_original_descriptions(self):
        self.assertEqual(self.rename("A private custom name").status_code, 200)
        self.service.retry(self.imported.import_id, classify=True)
        self.assertEqual(sorted(self.provider.calls[0]), ["CAFE", "SHOP"])
        self.service.upload(
            (HEADER + SHOP.replace("22.04.2026", "25.04.2026")).encode(), classify=False
        )
        fresh = next(
            e for e in self.service.history().entries if e.transaction_date == "2026-04-25"
        )
        self.assertIsNone(fresh.display_name)
        self.assertEqual(fresh.name_revision, 0)
        self.assertEqual(len(self.provider.calls), 1)

    def test_search_and_all_transaction_projections(self):
        self.assertEqual(self.rename("Lunch 100%_ ŽIVILA").status_code, 200)
        for search in ("žIvIlA", "100%_", "SHOP", "Merchant"):
            result = self.client.get("/api/ledger/dashboard", params={"search": search})
            self.assertEqual(result.status_code, 200, result.text)
            entries = result.json()["transactions"]["entries"]
            self.assertIn(self.before.id, [e["id"] for e in entries])
        self.assertEqual(self.service.dashboard(search="100%x").transactions.total, 0)
        group = next(g for g in self.service.review_groups().entries if g.namen == "SHOP")
        members = self.service.review().members(self.service.taxonomy(None), group.id, 25, 0)
        member = next(e for e in members.entries if e.id == self.before.id)
        self.assertEqual(member.display_name, "Lunch 100%_ ŽIVILA")

    def test_conflict_noop_validation_and_scope(self):
        self.assertEqual(self.rename().status_code, 200)
        self.assertEqual(self.rename("Different name").status_code, 409)
        self.assertEqual(self.rename(revision=1).json()["name_revision"], 1)
        for name in ("", "   ", "x" * 201, 7, True, "a\nb", "a\x00b", "a\u2028b"):
            with self.subTest(name=name):
                self.assertEqual(self.rename(name, 1).status_code, 422)
        for revision in (-1, False, "1", 9_007_199_254_740_991):
            self.assertEqual(self.rename(revision=revision).status_code, 422)
        self.assertEqual(
            self.client.put(
                self.url, json={"display_name": None, "expected_revision": 1, "owner_id": "other"}
            ).status_code,
            422,
        )
        self.assertEqual(self.client.put(self.url, json={"expected_revision": 1}).status_code, 422)
        with self.assertRaises(LedgerNotFound):
            TransactionNames(self.service.store.ledger).rename("other", self.before.id, None, 1)
        missing = self.client.put(
            "/api/ledger/transactions/missing/name",
            json={"display_name": None, "expected_revision": 0},
        )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self.rename(None, 1).status_code, 200)

    def test_storage_failure_does_not_change_name_or_revision(self):
        with closing(self.service.store.ledger.connect()) as db:
            db.execute("""CREATE TRIGGER synthetic_failure BEFORE UPDATE OF display_name
                ON transactions BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        self.assertEqual(self.rename().status_code, 503)
        after = next(e for e in self.service.history().entries if e.id == self.before.id)
        self.assertEqual(after, self.before)

    def test_upgrade_preserves_all_data_and_can_be_restored(self):
        old_path = self.path.parent / "old.sqlite3"
        with patch.dict(MIGRATIONS, ledger=MIGRATIONS["ledger"][:3]):
            old = TagStore(old_path)
            service = LedgerService(old, self.provider)
            with writable_by_current_code(old.ledger):
                imported = service.upload((HEADER + SHOP).encode(), classify=False).imported
                tx = service.queries.import_transaction_ids("local", imported.import_id, 0)[0]
                service.set_transfer(tx, True, 0)
        backup = self.path.parent / "restored.sqlite3"
        with closing(old.ledger.connect()) as db, closing(sqlite3.connect(backup)) as restored:
            tables = [
                r[0]
                for r in db.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table' AND name!='schema_migrations'"
                )
            ]
            before = {t: [dict(r) for r in db.execute(f"SELECT * FROM {t}")] for t in tables}
            db.backup(restored)
        for path in (old_path, backup):
            upgraded = TagStore(path)
            with closing(upgraded.ledger.connect()) as db:
                for table, original in before.items():
                    rows = [dict(r) for r in db.execute(f"SELECT * FROM {table}")]
                    if table == "transactions":
                        for row in rows:
                            self.assertIsNone(row.pop("display_name"))
                            self.assertEqual(row.pop("name_revision"), 0)
                            self.assertEqual(row.pop("source"), "imported")
                            self.assertIsNone(row.pop("deleted_at"))
                            self.assertEqual(row.pop("returns_revision"), 0)
                    self.assertEqual(rows, original)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                for assignment in ("display_name=''", "name_revision=-1", "name_revision=1.5"):
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(f"UPDATE transactions SET {assignment}")
