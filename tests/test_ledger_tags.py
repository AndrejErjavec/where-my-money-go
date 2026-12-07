import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.cache import CategoryCache
from app.import_service import import_csv
from app.migrations.runner import MIGRATIONS
from app.review import ReviewStore, group_id
from app.tag_store import TagStore
from app.taxonomy import CategoryDefinition, CategoryDraft, ClassifierVersion, TaxonomyConflict

CLASSIFIER = ClassifierVersion("synthetic-model", "prompt-v1")
HEADER = "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"
ROWS = (
    "TEST-ACCOUNT;1.4.2026;;1;SHOP;EUR;Alice\n"
    "TEST-ACCOUNT;2.4.2026;;2;SHOP;EUR;Bob\n"
    "TEST-ACCOUNT;3.4.2026;;3;CAFE;EUR;Cafe\n"
    "TEST-ACCOUNT;4.4.2026;;4;MISSING;EUR;\n"
)


class LedgerTagTests(unittest.TestCase):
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
        self.raw = (HEADER + ROWS).encode()
        import_csv(self.store.ledger, self.raw, owner_id="local", account_id="default")
        self.review.import_csv(self.raw, "synthetic.csv")
        with closing(self.store.ledger.connect()) as db:
            self.ids = [
                row["id"]
                for row in db.execute("SELECT id FROM transactions ORDER BY transaction_date")
            ]

    def resolve(self, ids=None, snapshot=None, classifier=CLASSIFIER):
        with patch(
            "app.categorizer.OpenAICategorizer", side_effect=AssertionError("AI must not be called")
        ) as provider:
            result = self.store.resolve_transactions(
                "local",
                (snapshot or self.snapshot).id,
                self.ids if ids is None else ids,
                classifier,
            )
        provider.assert_not_called()
        return result

    def snapshot_rows(self, table):
        with closing(self.store.ledger.connect()) as db:
            return [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]

    def exact(self, category="Travel", recipient="Alice", revision=0, reviewed=True):
        return self.review.save(
            [
                dict(
                    id=group_id("SHOP", "expense", recipient),
                    category=category,
                    revision=revision,
                    reviewed=reviewed,
                )
            ],
            {"Food", "Travel", "Unknown"},
        )

    def override(self, transaction_id, name="Food", reviewed=True):
        category_id = next(c.id for c in self.snapshot.categories if c.definition.name == name)
        with closing(self.store.ledger.connect()) as db, db:
            db.execute(
                "INSERT INTO transaction_overrides VALUES ('local','default',?,?,?, ?,1)",
                (transaction_id, self.snapshot.taxonomy_id, category_id, int(reviewed)),
            )

    def test_unknown_results_are_persisted_without_ai_or_financial_changes(self):
        before = {
            table: self.snapshot_rows(table)
            for table in ("transactions", "imports", "import_rows", "review_observations")
        }
        tags = self.resolve()
        self.assertTrue(
            all(
                tag.decision.category == "Unknown"
                and not tag.decision.reviewed
                and tag.needs_classification
                for tag in tags
            )
        )
        self.assertEqual(len(self.snapshot_rows("transaction_tags")), 4)
        self.store = TagStore(self.path)
        self.assertEqual(self.resolve(), tags)
        for table, rows in before.items():
            self.assertEqual(self.snapshot_rows(table), rows)

    def test_exact_then_broad_then_compatible_suggestion(self):
        self.cache.confirm({"SHOP": "Food"})
        self.exact()
        self.store.store_suggestions(
            "local", self.snapshot.id, {"SHOP": "Unknown", "CAFE": "Food"}, CLASSIFIER
        )
        tags = self.resolve()
        self.assertEqual(
            [(tag.decision.category, tag.decision.source) for tag in tags],
            [
                ("Travel", "exact_rule"),
                ("Food", "description_rule"),
                ("Food", "ai"),
                ("Unknown", "unknown"),
            ],
        )
        self.assertEqual(tags[0].decision.source_revision, "1")
        self.assertEqual(tags[2].classifier, CLASSIFIER)
        self.assertFalse(tags[2].decision.reviewed)

    def test_confirmed_unknown_blocks_fallback_and_ai_unknown_is_covered(self):
        self.cache.confirm({"SHOP": "Unknown"})
        self.exact(category="Unknown")
        self.store.store_suggestions(
            "local", self.snapshot.id, {"SHOP": "Food", "CAFE": "Unknown"}, CLASSIFIER
        )
        tags = self.resolve()
        self.assertEqual([tag.decision.category for tag in tags[:3]], ["Unknown"] * 3)
        self.assertTrue(tags[0].decision.reviewed)
        self.assertTrue(tags[1].decision.reviewed)
        self.assertFalse(tags[2].decision.reviewed)
        self.assertTrue(all(not tag.needs_classification for tag in tags[:3]))

    def test_bound_legacy_decisions_follow_stable_category_ids_across_rename(self):
        self.cache.confirm({"SHOP": "Food"})
        self.exact()
        initial = self.resolve()
        drafts = [
            CategoryDraft(
                CategoryDefinition(
                    {"Food": "Groceries", "Travel": "Transport"}.get(
                        c.definition.name, c.definition.name
                    ),
                    c.definition.description,
                    c.definition.examples,
                ),
                c.id,
            )
            for c in self.snapshot.categories
        ]
        renamed = self.store.revise_taxonomy("local", self.snapshot.taxonomy_id, 1, drafts)
        tags = self.resolve(snapshot=renamed)
        self.assertEqual([tag.decision.category for tag in tags[:2]], ["Transport", "Groceries"])
        self.assertEqual(
            [tag.category_id for tag in tags[:2]], [tag.category_id for tag in initial[:2]]
        )
        self.assertEqual(self.resolve(snapshot=renamed), tags)

    def test_transaction_override_precedes_exact_and_survives_category_rename(self):
        self.exact()
        self.override(self.ids[0], "Unknown", reviewed=False)
        tags = self.resolve()
        self.assertEqual(tags[0].decision.source, "override")
        self.assertEqual(tags[0].decision.category, "Unknown")
        self.assertFalse(tags[0].decision.reviewed)
        self.assertFalse(tags[0].needs_classification)
        # Rename an explicitly identified category, preserving its stable assignment.
        self.override(self.ids[1], "Food")
        drafts = [
            CategoryDraft(CategoryDefinition("Groceries", c.definition.description), c.id)
            if c.definition.name == "Food"
            else CategoryDraft(c.definition, c.id)
            for c in self.snapshot.categories
        ]
        renamed = self.store.revise_taxonomy("local", self.snapshot.taxonomy_id, 1, drafts)
        self.assertEqual(self.resolve(snapshot=renamed)[1].decision.category, "Groceries")

    def test_missing_counterparty_and_direction_are_exact_not_wildcards(self):
        self.exact()
        extra = "TEST-ACCOUNT;5.4.2026;1;;SHOP;EUR;Alice\nTEST-ACCOUNT;6.4.2026;;1;SHOP;EUR;\n"
        import_csv(
            self.store.ledger, (HEADER + extra).encode(), owner_id="local", account_id="default"
        )
        with closing(self.store.ledger.connect()) as db:
            ids = [
                row["id"]
                for row in db.execute("SELECT id FROM transactions ORDER BY transaction_date")
            ]
        tags = self.resolve(ids)
        self.assertEqual(tags[0].decision.category, "Travel")
        self.assertTrue(all(tag.decision.category == "Unknown" for tag in tags[1:]))

    def test_legacy_ai_with_unknown_provenance_is_not_used(self):
        self.cache.store_ai({"SHOP": "Food"}, self.snapshot.fingerprint)
        self.assertTrue(self.resolve()[0].needs_classification)

    def test_changed_decisions_and_undo_are_seen_on_explicit_resolution(self):
        batch = self.exact()
        initial = self.resolve()
        self.review.undo(batch["batch_id"])
        after = self.resolve()
        self.assertEqual(after[0].decision.source, "unknown")
        self.assertEqual(after[0].revision, initial[0].revision + 1)
        self.assertEqual(after[1].revision, initial[1].revision)

    def test_repeated_resolution_is_noop_and_classifier_change_recomputes(self):
        self.store.store_suggestions("local", self.snapshot.id, {"CAFE": "Food"}, CLASSIFIER)
        first = self.resolve()
        persisted = self.snapshot_rows("transaction_tags")
        self.assertEqual(self.resolve(), first)
        self.assertEqual(self.snapshot_rows("transaction_tags"), persisted)
        changed = self.resolve(classifier=ClassifierVersion("other-model", "prompt-v1"))
        self.assertTrue(changed[2].needs_classification)
        self.assertIsNone(changed[2].classifier)
        self.assertEqual(changed[2].revision, 2)

    def test_clearing_cache_preserves_assignments_provenance_and_human_decisions(self):
        self.exact(category="Unknown")
        self.override(self.ids[1])
        self.store.store_suggestions("local", self.snapshot.id, {"CAFE": "Food"}, CLASSIFIER)
        before = self.resolve()
        persisted = self.snapshot_rows("transaction_tags")
        overrides = self.snapshot_rows("transaction_overrides")
        rules = self.snapshot_rows("review_rules")
        self.store.clear_suggestions("local", self.snapshot.taxonomy_id)
        self.assertEqual(self.snapshot_rows("transaction_tags"), persisted)
        self.assertEqual(self.snapshot_rows("transaction_overrides"), overrides)
        self.assertEqual(self.snapshot_rows("review_rules"), rules)
        after = self.resolve()
        self.assertEqual(after[:2], before[:2])
        self.assertTrue(after[2].needs_classification)

    def test_invalid_selections_and_stale_taxonomies_have_no_partial_saves(self):
        for ids in ([self.ids[0], "missing"], [self.ids[0], self.ids[0]], ["missing"] * 1001):
            with self.assertRaises(ValueError):
                self.resolve(ids)
        self.assertEqual(self.snapshot_rows("transaction_tags"), [])
        self.store.revise_taxonomy(
            "local",
            self.snapshot.taxonomy_id,
            1,
            [
                CategoryDraft(CategoryDefinition("Food", "Changed")),
                CategoryDraft(CategoryDefinition("Travel", "Transport")),
            ],
        )
        with self.assertRaises(TaxonomyConflict):
            self.resolve()
        self.assertEqual(self.snapshot_rows("transaction_tags"), [])

    def test_failed_save_rolls_back_the_entire_resolution_batch(self):
        initial = self.resolve()
        before = self.snapshot_rows("transaction_tags")
        self.cache.confirm({"SHOP": "Food"})
        with closing(self.store.ledger.connect()) as db:
            db.execute(f"""CREATE TRIGGER fail_tag BEFORE UPDATE ON transaction_tags
                WHEN NEW.transaction_id='{self.ids[1]}' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.resolve()
        self.assertEqual(self.snapshot_rows("transaction_tags"), before)
        self.assertEqual(self.snapshot_rows("legacy_decision_categories"), [])
        self.assertEqual(initial[0].revision, 1)

    def test_resolution_chunks_selections_without_losing_repeated_transactions(self):
        rows = "TEST-ACCOUNT;1.5.2026;;1;BULK;EUR;Merchant\n" * 401
        import_csv(
            self.store.ledger, (HEADER + rows).encode(), owner_id="local", account_id="default"
        )
        with closing(self.store.ledger.connect()) as db:
            ids = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM transactions WHERE owner_id='local' AND namen='BULK'"
                )
            ]
        tags = self.resolve(ids)
        self.assertEqual(len(tags), 401)
        self.assertTrue(all(tag.needs_classification for tag in tags))

    def test_cross_owner_access_and_references_are_rejected(self):
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("INSERT INTO owners (id) VALUES ('other')")
            db.execute(
                "INSERT INTO accounts (id,owner_id,name,currency) VALUES ('other','other','Other','EUR')"
            )
        other = self.store.create_taxonomy(
            "other",
            "Other",
            [
                CategoryDraft(CategoryDefinition("Food", "Food")),
                CategoryDraft(CategoryDefinition("Travel", "Travel")),
            ],
        )
        with self.assertRaises(ValueError):
            self.store.resolve_transactions("other", other.id, self.ids, CLASSIFIER)
        import_csv(
            self.store.ledger, (HEADER + ROWS).encode(), owner_id="other", account_id="other"
        )
        self.cache.confirm({"SHOP": "Food"})
        self.exact()
        with closing(self.store.ledger.connect()) as db:
            ids = [
                row[0] for row in db.execute("SELECT id FROM transactions WHERE owner_id='other'")
            ]
        tags = self.store.resolve_transactions("other", other.id, ids, CLASSIFIER)
        self.assertTrue(all(tag.needs_classification for tag in tags))
        with closing(self.store.ledger.connect()) as db, db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE transaction_tags SET owner_id='local'")

    def test_migration_preserves_prior_suggestions_taxonomy_and_ledger(self):
        path = Path(self.temp.name) / "v1.sqlite3"
        with patch.dict(MIGRATIONS, tags=MIGRATIONS["tags"][:1]):
            old = TagStore(path)
        snapshot = old.create_taxonomy(
            "local",
            "Old",
            [
                CategoryDraft(CategoryDefinition("Food", "Food")),
                CategoryDraft(CategoryDefinition("Travel", "Travel")),
            ],
        )
        old.store_suggestions("local", snapshot.id, {"SHOP": "Food"}, CLASSIFIER)
        import_csv(old.ledger, self.raw, owner_id="local", account_id="default")
        columns = "id,version_id,taxonomy_fingerprint,description_key,category_id,model"
        with closing(old.ledger.connect()) as db:
            before = list(db.iterdump())
            suggestions = db.execute(f"SELECT {columns} FROM ai_suggestions").fetchall()
        migrated = TagStore(path)
        with closing(migrated.ledger.connect()) as db:
            after = list(db.iterdump())
            # tags_006 adds a column to ai_suggestions, so compare its rows by value.
            self.assertTrue(all(line in after for line in before if "ai_suggestions" not in line))
            self.assertEqual(
                db.execute(f"SELECT {columns} FROM ai_suggestions").fetchall(), suggestions
            )
            self.assertEqual(
                [r[0] for r in db.execute("SELECT carried_from FROM ai_suggestions")], [None]
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(migrated.current_taxonomy("local", snapshot.taxonomy_id), snapshot)
