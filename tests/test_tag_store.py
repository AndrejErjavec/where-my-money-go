import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.cache import CategoryCache
from app.import_service import import_csv
from app.ledger import LedgerStore
from app.migrations.runner import MIGRATIONS
from app.review import ReviewStore, group_id
from app.tag_store import TagStore
from app.taxonomy import CategoryDefinition, CategoryDraft, ClassifierVersion, TaxonomyConflict

FOOD = CategoryDefinition("Food", "Food for home", ("Synthetic shop",))
TRAVEL = CategoryDefinition("Travel", "Transport and travel", ("Synthetic bus",))
CLASSIFIER = ClassifierVersion("synthetic-model", "prompt-v1")


class TagStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cache.sqlite3"
        self.store = TagStore(self.path)
        self.snapshot = self.store.create_taxonomy(
            "local", "Main", [CategoryDraft(FOOD), CategoryDraft(TRAVEL)]
        )

    def lookup(self, snapshot=None, classifier=CLASSIFIER, descriptions=("SHOP",)):
        return self.store.lookup_suggestions(
            "local", (snapshot or self.snapshot).id, descriptions, classifier
        )

    def save(self, assignments=None, snapshot=None, classifier=CLASSIFIER):
        return self.store.store_suggestions(
            "local",
            (snapshot or self.snapshot).id,
            assignments if assignments is not None else {"SHOP": "Food"},
            classifier,
        )

    def revise(self, drafts, snapshot=None):
        current = snapshot or self.snapshot
        return self.store.revise_taxonomy("local", current.taxonomy_id, current.revision, drafts)

    def test_snapshots_suggestions_and_ids_survive_reopening(self):
        saved = self.save({"SHOP": "Food", " shop ": "Food"})
        self.store = TagStore(self.path)
        self.assertEqual(
            self.store.current_taxonomy("local", self.snapshot.taxonomy_id), self.snapshot
        )
        self.assertEqual(
            self.lookup(descriptions=("SHOP", "ＳＨＯＰ", " shop "))["ＳＨＯＰ"], saved["SHOP"]
        )
        self.assertEqual(
            [category.definition.name for category in self.snapshot.categories],
            ["Food", "Travel", "Unknown"],
        )
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ai_suggestions").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_identical_taxonomy_save_is_a_noop(self):
        same = self.revise([CategoryDraft(FOOD), CategoryDraft(TRAVEL)])
        self.assertEqual(same, self.snapshot)

    def test_rename_keeps_id_and_historical_names_and_provenance(self):
        old = self.save()["SHOP"]
        food_id = self.snapshot.categories[0].id
        renamed = self.revise(
            [
                CategoryDraft(
                    CategoryDefinition("Groceries", FOOD.description, FOOD.examples), food_id
                ),
                CategoryDraft(TRAVEL),
            ]
        )
        self.assertEqual(renamed.categories[0].id, food_id)
        self.assertEqual(self.store.get_version("local", self.snapshot.id), self.snapshot)
        self.assertEqual(self.lookup()["SHOP"], old)
        self.assertEqual(self.lookup(renamed), {})
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(
                tuple(db.execute("SELECT version_id,category_id FROM ai_suggestions").fetchone()),
                (self.snapshot.id, food_id),
            )

    def test_guidance_and_classifier_changes_prevent_reuse(self):
        self.save()
        for definition in (
            CategoryDefinition("Food", "Changed definition", FOOD.examples),
            CategoryDefinition("Food", FOOD.description, ("Changed example",)),
        ):
            with self.subTest(definition=definition):
                current = self.store.current_taxonomy("local", self.snapshot.taxonomy_id)
                updated = self.revise([CategoryDraft(definition), CategoryDraft(TRAVEL)], current)
                self.assertNotEqual(updated.fingerprint, self.snapshot.fingerprint)
                self.assertEqual(self.lookup(updated), {})
        for classifier in (
            ClassifierVersion("other-model", "prompt-v1"),
            ClassifierVersion("synthetic-model", "prompt-v2"),
            ClassifierVersion("synthetic-model", "prompt-v1", 2),
        ):
            self.assertEqual(self.lookup(classifier=classifier), {})
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.save(classifier=ClassifierVersion("synthetic-model", "prompt-v1", 2))

    def test_returning_to_identical_guidance_reuses_compatible_suggestion(self):
        suggestion = self.save()["SHOP"]
        changed = self.revise(
            [CategoryDraft(CategoryDefinition("Food", "Temporary guidance")), CategoryDraft(TRAVEL)]
        )
        restored = self.revise([CategoryDraft(FOOD), CategoryDraft(TRAVEL)], changed)
        self.assertEqual(restored.fingerprint, self.snapshot.fingerprint)
        self.assertEqual(self.lookup(restored)["SHOP"], suggestion)

    def test_reassigned_category_ids_do_not_reinterpret_old_suggestions(self):
        original = self.save()["SHOP"]
        food_id, travel_id = [category.id for category in self.snapshot.categories[:2]]
        swapped = self.revise([CategoryDraft(FOOD, travel_id), CategoryDraft(TRAVEL, food_id)])
        self.assertEqual(swapped.fingerprint, self.snapshot.fingerprint)
        self.assertEqual(self.lookup(swapped), {})
        new = self.save(snapshot=swapped)["SHOP"]
        self.assertEqual(new.category_id, travel_id)
        self.assertNotEqual(new.id, original.id)
        self.assertEqual(self.lookup()["SHOP"], original)

    def test_suggestions_for_removed_categories_are_not_reused(self):
        original = self.save()["SHOP"]
        replacement = self.revise(
            [CategoryDraft(CategoryDefinition("Other", "Other purchases")), CategoryDraft(TRAVEL)]
        )
        self.assertEqual(self.lookup(replacement), {})
        self.assertEqual(self.lookup()["SHOP"], original)

    def test_invalid_suggestion_batches_are_atomic(self):
        for assignments in (
            {"SHOP": "Food", "BUS": "Invented"},
            {" ": "Food"},
            {"SHOP": "Food", " shop ": "Travel"},
        ):
            with self.subTest(assignments=assignments), self.assertRaises(ValueError):
                self.save(assignments)
            self.assertEqual(self.lookup(), {})

    def test_first_compatible_result_is_not_overwritten_by_later_responses(self):
        original = self.save()["SHOP"]
        later = self.save({"SHOP": "Travel"})["SHOP"]
        self.assertEqual(later, original)

    def test_large_cache_lookups_are_chunked_and_complete(self):
        assignments = {f"Synthetic shop {index}": "Food" for index in range(1100)}
        self.save(assignments)
        self.assertEqual(len(self.lookup(descriptions=list(assignments))), 1100)

    def test_taxonomy_conflicts_and_bad_ids_leave_no_partial_version(self):
        self.revise([CategoryDraft(CategoryDefinition("Food", "Changed")), CategoryDraft(TRAVEL)])
        with self.assertRaises(TaxonomyConflict):
            self.revise([CategoryDraft(FOOD), CategoryDraft(TRAVEL)])
        current = self.store.current_taxonomy("local", self.snapshot.taxonomy_id)
        for drafts in (
            [CategoryDraft(FOOD, "missing"), CategoryDraft(TRAVEL)],
            [CategoryDraft(FOOD), CategoryDraft(FOOD)],
        ):
            with self.assertRaises(ValueError):
                self.revise(drafts, current)
        self.assertEqual(self.store.current_taxonomy("local", self.snapshot.taxonomy_id), current)
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM taxonomy_versions").fetchone()[0], 2)

    def test_owner_and_taxonomy_scopes_are_enforced(self):
        self.save()
        other_taxonomy = self.store.create_taxonomy(
            "local", "Second", [CategoryDraft(FOOD), CategoryDraft(TRAVEL)]
        )
        self.assertEqual(self.lookup(other_taxonomy), {})
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("INSERT INTO owners (id) VALUES ('other')")
        other = self.store.create_taxonomy(
            "other", "Other", [CategoryDraft(FOOD), CategoryDraft(TRAVEL)]
        )
        for operation in (
            lambda: self.store.get_version("other", self.snapshot.id),
            lambda: self.store.current_taxonomy("other", self.snapshot.taxonomy_id),
            lambda: self.store.lookup_suggestions("other", self.snapshot.id, ["SHOP"], CLASSIFIER),
            lambda: self.store.store_suggestions(
                "other", self.snapshot.id, {"SHOP": "Food"}, CLASSIFIER
            ),
            lambda: self.store.clear_suggestions("other", self.snapshot.taxonomy_id),
            lambda: self.store.revise_taxonomy(
                "other",
                other.taxonomy_id,
                1,
                [CategoryDraft(FOOD, self.snapshot.categories[0].id), CategoryDraft(TRAVEL)],
            ),
        ):
            with self.assertRaises(ValueError):
                operation()
        self.assertEqual(self.store.lookup_suggestions("other", other.id, ["SHOP"], CLASSIFIER), {})

    def test_schema_rejects_cross_owner_suggestion_references(self):
        self.save()
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("INSERT INTO owners (id) VALUES ('other')")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE ai_suggestions SET owner_id='other'")

    def test_clearing_suggestions_preserves_ledger_human_decisions_and_history(self):
        cache = CategoryCache(self.path)
        cache.confirm({"SHOP": "Unknown"})
        cache.store_ai({"OLD": "Travel"}, "legacy-hash")
        review = ReviewStore(cache)
        review.import_csv(b"NAMEN;tip;recipient\nSHOP;breme;Merchant\n", "synthetic.csv")
        batch = review.save(
            [
                dict(
                    id=group_id("SHOP", "expense", "Merchant"),
                    category="Unknown",
                    reviewed=True,
                    revision=0,
                )
            ],
            {"Unknown"},
        )
        raw = Path(__file__).with_name("fixtures").joinpath("bank-export.csv").read_bytes()
        import_csv(self.store.ledger, raw, owner_id="local", account_id="default")
        self.save()
        with closing(self.store.ledger.connect()) as db:
            protected = {
                table: [tuple(row) for row in db.execute(f"SELECT * FROM {table}")]
                for table in (
                    "transactions",
                    "imports",
                    "import_rows",
                    "confirmed_categories",
                    "ai_categories",
                    "review_rules",
                    "review_batches",
                )
            }
        self.assertEqual(self.store.clear_suggestions("local", self.snapshot.taxonomy_id), 1)
        self.assertEqual(self.lookup(), {})
        self.assertEqual(self.store.get_version("local", self.snapshot.id), self.snapshot)
        with closing(self.store.ledger.connect()) as db:
            for table, before in protected.items():
                self.assertEqual(
                    [tuple(row) for row in db.execute(f"SELECT * FROM {table}")], before
                )
        self.assertEqual(review.undo(batch["batch_id"]), {"undone": 1})

    def test_migration_preserves_legacy_cache_without_inventing_provenance(self):
        path = Path(self.temp.name) / "legacy.sqlite3"
        cache = CategoryCache(path)
        cache.confirm({"SHOP": "Unknown"})
        cache.store_ai({"CAFE": "Food"}, "legacy-hash")
        ReviewStore(cache)
        LedgerStore(path)
        with closing(sqlite3.connect(path)) as db:
            before = list(db.iterdump())
        migrated = TagStore(path)
        with closing(migrated.ledger.connect()) as db:
            after = list(db.iterdump())
            self.assertTrue(all(line in after for line in before))
            self.assertEqual(db.execute("SELECT count(*) FROM ai_suggestions").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM taxonomies").fetchone()[0], 0)

    def test_failed_tag_migration_is_atomic_and_retryable(self):
        path = Path(self.temp.name) / "failure.sqlite3"
        ledger = LedgerStore(path)
        bad = Path(self.temp.name) / "tags_002.sql"
        bad.write_text("INSERT INTO missing_table VALUES (1);\n")
        with patch.dict(MIGRATIONS, tags=(*MIGRATIONS["tags"], bad)):
            with self.assertRaises(sqlite3.OperationalError):
                TagStore(path)
        with closing(ledger.connect()) as db:
            self.assertIsNone(
                db.execute("SELECT name FROM sqlite_master WHERE name='taxonomies'").fetchone()
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM schema_migrations WHERE component='tags'"
                ).fetchone()[0],
                0,
            )
        TagStore(path)
