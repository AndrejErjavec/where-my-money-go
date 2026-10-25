import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.cache import CategoryCache
from app.migrations.runner import MIGRATIONS, MigrationError, migrate
from app.review import ReviewStore, group_id

LEGACY_SCHEMA = Path(__file__).with_name("legacy_schema.sql").read_text()


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cache.sqlite3"

    def snapshot(self, path=None):
        with closing(sqlite3.connect(path or self.path)) as db:
            tables = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name!='schema_migrations'"
            ).fetchall()
            return {
                name: db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
                for (name,) in tables
            }

    def test_fresh_initialization_and_reopening_are_idempotent(self):
        cache = CategoryCache(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertIsNone(
                db.execute("SELECT name FROM sqlite_master WHERE name='review_groups'").fetchone()
            )
        ReviewStore(cache)
        before = self.snapshot()
        ReviewStore(CategoryCache(self.path))
        self.assertEqual(self.snapshot(), before)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT component, version FROM schema_migrations ORDER BY component"
                ).fetchall(),
                [("cache", 1), ("review", 1)],
            )
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_legacy_review_data_and_undo_survive_adoption_and_restore(self):
        gid = group_id("SHOP", "expense", "Merchant")
        changes = json.dumps([dict(id=gid, before=None, after_revision=3)])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(LEGACY_SCHEMA)
            db.execute("INSERT INTO confirmed_categories VALUES ('shop','SHOP','Unknown','old')")
            db.execute("INSERT INTO ai_categories VALUES ('taxonomy','shop','SHOP','Food','old')")
            db.execute("INSERT INTO transaction_context VALUES ('shop','expense','Merchant')")
            db.execute("INSERT INTO review_imports VALUES ('file','synthetic.csv','old',1)")
            db.execute(
                "INSERT INTO review_groups VALUES (?,'SHOP','shop','expense','Merchant','merchant')",
                (gid,),
            )
            db.execute(
                "INSERT INTO review_observations VALUES ('file',2,?,'SHOP','Merchant','Food')",
                (gid,),
            )
            db.execute("INSERT INTO review_rules VALUES (?,'Food',1,3)", (gid,))
            db.execute("INSERT INTO review_batches VALUES ('batch',?,0,'old')", (changes,))
            db.execute("INSERT INTO review_batches VALUES ('already-undone','[]',1,'old')")
        before = self.snapshot()
        # Rehearse restoration of a consistent legacy backup on a disposable copy.
        restored = Path(self.temp.name) / "restored.sqlite3"
        with (
            closing(sqlite3.connect(self.path)) as source,
            closing(sqlite3.connect(restored)) as dest,
        ):
            source.backup(dest)
        self.assertEqual(self.snapshot(restored), before)
        store = ReviewStore(CategoryCache(self.path))
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(Path(str(self.path) + ".pre-review-v1.bak").exists())
        self.assertEqual(
            store.resolve([("SHOP", "expense", "Merchant")], "taxonomy", {"Food", "Unknown"}),
            ["Food"],
        )
        self.assertEqual(store.undo("batch"), {"undone": 1})
        restored_store = ReviewStore(CategoryCache(restored))
        self.assertEqual(self.snapshot(restored), before)
        self.assertEqual(restored_store.undo("batch"), {"undone": 1})
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute("SELECT category,reviewed,revision FROM review_rules").fetchone(),
                (None, 0, 4),
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_legacy_cache_upgrade_preserves_mappings_and_seeds_context(self):
        cache_sql = LEGACY_SCHEMA.split("CREATE TABLE IF NOT EXISTS review_imports")[0]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(cache_sql)
            db.execute("INSERT INTO confirmed_categories VALUES ('shop','SHOP','Unknown','old')")
            db.execute("INSERT INTO ai_categories VALUES ('taxonomy','cafe','CAFE','Food','old')")
            db.execute("INSERT INTO transaction_context VALUES ('shop','expense','Merchant')")
        before = self.snapshot()
        store = ReviewStore(CategoryCache(self.path))
        after = self.snapshot()
        for table, rows in before.items():
            self.assertEqual(after[table], rows)
        self.assertEqual(
            store.resolve(
                [("SHOP", "expense", "Merchant"), ("CAFE", "expense", "")],
                "taxonomy",
                {"Food", "Unknown"},
            ),
            ["Unknown", "Food"],
        )
        self.assertEqual(len(after["review_groups"]), 1)
        self.assertEqual(after["review_observations"], [])
        with closing(sqlite3.connect(str(self.path) + ".pre-review-v1.bak")) as db:
            self.assertEqual(
                db.execute("SELECT * FROM confirmed_categories").fetchall(),
                before["confirmed_categories"],
            )

    def test_failed_upgrade_rolls_back_sql_and_history_and_can_retry(self):
        CategoryCache(self.path)
        bad = Path(self.temp.name) / "cache_002.sql"
        bad.write_text(
            "CREATE TABLE temporary_change (id INTEGER);\nINSERT INTO missing_table VALUES (1);\n"
        )
        with closing(sqlite3.connect(self.path)) as db:
            with patch.dict(MIGRATIONS, cache=(*MIGRATIONS["cache"], bad)):
                with self.assertRaises(sqlite3.OperationalError):
                    migrate(db, "cache")
            self.assertFalse(db.in_transaction)
            self.assertIsNone(
                db.execute(
                    "SELECT name FROM sqlite_master WHERE name='temporary_change'"
                ).fetchone()
            )
            self.assertEqual(db.execute("SELECT version FROM schema_migrations").fetchall(), [(1,)])
            bad.write_text("CREATE TABLE temporary_change (id INTEGER);\n")
            with patch.dict(MIGRATIONS, cache=(*MIGRATIONS["cache"], bad)):
                migrate(db, "cache")
            self.assertEqual(
                db.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall(),
                [(1,), (2,)],
            )

    def test_changed_future_and_gapped_histories_are_rejected_without_writes(self):
        CategoryCache(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            for version, checksum in [(1, "changed"), (2, "future")]:
                with self.subTest(version=version):
                    db.execute(
                        "UPDATE schema_migrations SET version=?,checksum=?", (version, checksum)
                    )
                    db.commit()
                    before = list(db.iterdump())
                    with self.assertRaises(MigrationError):
                        migrate(db, "cache")
                    self.assertEqual(list(db.iterdump()), before)

    def test_failed_fresh_initialization_leaves_no_partial_schema(self):
        bad = Path(self.temp.name) / "cache_001.sql"
        bad.write_text("CREATE TABLE partial (id INTEGER);\nINVALID SQL;\n")
        with closing(sqlite3.connect(self.path)) as db:
            with patch.dict(MIGRATIONS, cache=(bad,)):
                with self.assertRaises(sqlite3.OperationalError):
                    migrate(db, "cache")
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
            migrate(db, "cache")
            self.assertEqual(db.execute("SELECT version FROM schema_migrations").fetchall(), [(1,)])

    def test_future_legacy_version_is_not_downgraded(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA user_version=2")
            with self.assertRaises(MigrationError):
                migrate(db, "cache")
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])

    def test_migration_does_not_commit_a_callers_pending_work(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE caller_data (id INTEGER)")
            db.execute("INSERT INTO caller_data VALUES (1)")
            with self.assertRaises(MigrationError):
                migrate(db, "cache")
            self.assertTrue(db.in_transaction)
            db.rollback()
            self.assertEqual(db.execute("SELECT * FROM caller_data").fetchall(), [])

    def test_concurrent_initializers_apply_each_migration_once(self):
        def initialize(_):
            with closing(sqlite3.connect(self.path, timeout=10)) as db:
                migrate(db, "cache")
                migrate(db, "review")

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(initialize, range(4)))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], 2)
