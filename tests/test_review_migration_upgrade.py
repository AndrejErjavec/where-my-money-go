import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.cache import CategoryCache
from app.ledger_service import LedgerService
from app.main import app
from app.migrations.runner import MIGRATIONS, MigrationError
from app.review import ReviewStore
from app.tag_store import TagStore
from app.taxonomy import CategoryDraft
from tests.test_ledger_api import HEADER, SHOP, Provider

ORIGINAL_TAGS_003_CHECKSUM = "8f374d560e9389aaae216b78a1cae5c9f2a7e63f0a7e75488fb4ee0474675396"


class ReviewMigrationUpgradeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.path = self.directory / "synthetic.sqlite3"
        self.provider = Provider()

    def seed_applied_v3(self):
        with patch.dict(MIGRATIONS, tags=MIGRATIONS["tags"][:3]):
            store = TagStore(self.path)
        service = LedgerService(store, self.provider)
        service.upload((HEADER + SHOP + SHOP).encode(), classify=False)
        rules = ReviewStore(CategoryCache(self.path))
        with closing(rules.connect()) as db, db:
            identity = rules._ensure_group(db, "SHOP", "expense", "Merchant")
        rules.save([{"id": identity, "category": "Bank fees", "revision": 0}], {"Bank fees"})
        snapshot = service.taxonomy(None)
        entries = service.history().entries
        ids = [entry.id for entry in entries]
        store.resolve_transactions("local", snapshot.id, ids, service.classifier)
        fee_id = next(c.id for c in snapshot.categories if c.definition.name == "Bank fees")
        renamed = store.revise_taxonomy(
            "local",
            snapshot.taxonomy_id,
            snapshot.revision,
            [
                CategoryDraft(
                    replace(c.definition, name="Renamed fees") if c.id == fee_id else c.definition,
                    category_id=c.id,
                )
                for c in snapshot.categories
            ],
        )
        rules.save([{"id": identity, "category": "Groceries", "revision": 1}], {"Groceries"})
        tags = store.resolve_transactions("local", renamed.id, ids, service.classifier)
        transfer = service.set_transfer(ids[0], True, 0)
        with closing(store.ledger.connect()) as db, db:
            db.execute(
                """INSERT INTO ledger_review_batches
                (id,owner_id,taxonomy_id,version_id,created_at) VALUES ('old-batch','local',?,?,?)""",
                (renamed.taxonomy_id, renamed.id, "2026-10-30T10:00:00Z"),
            )
            db.execute(
                """INSERT INTO ledger_review_changes
                (id,batch_id,owner_id,kind,group_id,before_category,before_reviewed,after_rule_revision)
                VALUES ('old-rule','old-batch','local','rule',?,'Bank fees',1,2)""",
                (identity,),
            )
            for index, tag in enumerate(tags):
                db.execute(
                    """INSERT INTO ledger_review_changes
                    (id,batch_id,owner_id,kind,group_id,account_id,transaction_id,
                     after_tag_revision,transfer_change_id)
                    VALUES (?,'old-batch','local','transaction',?,'default',?,?,?)""",
                    (
                        f"old-transaction-{index}",
                        identity,
                        tag.transaction_id,
                        tag.revision,
                        transfer.batch_id if tag.transaction_id == ids[0] else None,
                    ),
                )
        return renamed, fee_id

    def snapshot(self, path=None):
        with closing(sqlite3.connect(path or self.path)) as db:
            tables = db.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name!='schema_migrations'"
            ).fetchall()
            return {
                name: (
                    [row[1] for row in db.execute(f'PRAGMA table_info("{name}")')],
                    sorted(db.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr),
                )
                for (name,) in tables
            }

    def assert_preserved(self, before, path=None):
        with closing(sqlite3.connect(path or self.path)) as db:
            for name, (columns, values) in before.items():
                fields = ",".join(f'"{column}"' for column in columns)
                self.assertEqual(
                    sorted(db.execute(f'SELECT {fields} FROM "{name}"').fetchall(), key=repr),
                    values,
                    name,
                )
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_original_applied_artifact_is_restored_byte_for_byte(self):
        source = MIGRATIONS["tags"][2].read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), ORIGINAL_TAGS_003_CHECKSUM)

    def test_applied_v3_upgrade_preserves_history_restore_and_undo_category_identity(self):
        snapshot, fee_id = self.seed_applied_v3()
        before = self.snapshot()
        backup = self.directory / "backup.sqlite3"
        restored = self.directory / "restored.sqlite3"
        with (
            closing(sqlite3.connect(self.path)) as source,
            closing(sqlite3.connect(backup)) as dest,
        ):
            source.backup(dest)
        with closing(sqlite3.connect(backup)) as source, closing(sqlite3.connect(restored)) as dest:
            source.backup(dest)
        self.assertEqual(self.snapshot(restored), before)
        for path in (self.path, restored):
            store = TagStore(path)
            self.assert_preserved(before, path)
            with closing(store.ledger.connect()) as db:
                rule = db.execute(
                    "SELECT * FROM ledger_review_changes WHERE id='old-rule'"
                ).fetchone()
                self.assertEqual(rule["taxonomy_id"], snapshot.taxonomy_id)
                self.assertEqual(rule["before_category_id"], fee_id)
                self.assertEqual(
                    db.execute(
                        "SELECT checksum FROM schema_migrations WHERE component='tags' AND version=3"
                    ).fetchone()[0],
                    ORIGINAL_TAGS_003_CHECKSUM,
                )
                self.assertEqual(
                    db.execute(
                        "SELECT MAX(version) FROM schema_migrations WHERE component='tags'"
                    ).fetchone()[0],
                    6,
                )
                self.assertEqual(
                    {r[0] for r in db.execute("SELECT origin FROM ledger_review_batches")},
                    {"person"},
                )
            service = LedgerService(store, self.provider)
            service.undo_review("old-batch")
            entries = service.history().entries
            self.assertEqual({entry.tag.category_name for entry in entries}, {"Renamed fees"})
            self.assertTrue(all(not entry.is_internal_transfer for entry in entries))
            with closing(store.ledger.connect()) as db:
                self.assertEqual(
                    db.execute(
                        "SELECT undone FROM ledger_review_batches WHERE id='old-batch'"
                    ).fetchone()[0],
                    1,
                )
        self.assertEqual(self.provider.calls, [])

    def test_pending_failure_rolls_back_table_rebuild_and_original_history(self):
        self.seed_applied_v3()
        before = self.snapshot()
        bad = self.directory / "tags_005.sql"
        bad.write_text(
            "CREATE TABLE synthetic_partial (id INTEGER);\nSELECT * FROM missing_synthetic_table;\n"
        )
        with patch.dict(MIGRATIONS, tags=(*MIGRATIONS["tags"], bad)):
            with self.assertRaises(sqlite3.OperationalError):
                TagStore(self.path)
        self.assert_preserved(before)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT MAX(version) FROM schema_migrations WHERE component='tags'"
                ).fetchone()[0],
                3,
            )
            self.assertNotIn(
                "taxonomy_id",
                [row[1] for row in db.execute("PRAGMA table_info(ledger_review_changes)")],
            )
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE name='ledger_review_batches_scope'"
                ).fetchone()
            )
        TagStore(self.path)
        self.assert_preserved(before)

    def test_unknown_checksum_still_blocks_migrations(self):
        self.seed_applied_v3()
        before = self.snapshot()
        tampered = self.directory / "tags_003.sql"
        tampered.write_text(MIGRATIONS["tags"][2].read_text() + "\n-- unexpected edit\n")
        with patch.dict(
            MIGRATIONS, tags=(*MIGRATIONS["tags"][:2], tampered, MIGRATIONS["tags"][3])
        ):
            with self.assertRaisesRegex(
                MigrationError, r"Applied tags migration 003 .* has changed"
            ):
                TagStore(self.path)
        self.assert_preserved(before)

    def test_migration_integrity_failure_returns_actionable_503(self):
        message = "Applied tags migration 003 (tags_003.sql) has changed."
        with patch("app.ledger_api.TagStore", side_effect=MigrationError(message)):
            with TestClient(app) as client:
                response = client.get("/api/ledger/context")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": message})
