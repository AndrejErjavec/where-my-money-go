import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.cache import CategoryCache
from app.main import app, default_categories
from app.review import ReviewConflict, ReviewStore, group_id
from app.taxonomy import taxonomy_fingerprint

SOURCE = (
    "tip;NAMEN;UDELEŽENEC - NAZIV;category\n"
    "breme;PLAČILO;Alice;Unknown\n"
    "breme;PLAČILO;Alice;Unknown\n"
    "breme;PLAČILO;Bob;Unknown\n"
    "dobro;PLAČILO;Alice;Income\n"
).encode("utf-8")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = CategoryCache(Path(self.temp.name) / "cache.sqlite3")
        self.cache.confirm({"PLAČILO": "Unknown"})
        self.store = ReviewStore(self.cache)
        self.taxonomy = default_categories()
        self.allowed = {c.name for c in self.taxonomy}
        self.fingerprint = taxonomy_fingerprint(self.taxonomy)
        self.import_id = self.store.import_csv(SOURCE, "reviewed.csv")

    def state(self):
        return self.store.state(self.fingerprint, self.allowed, self.import_id)

    def update(self, recipient="Alice", direction="expense", category="Groceries", revision=0):
        return dict(
            id=group_id("PLAČILO", direction, recipient), category=category, revision=revision
        )

    def test_repeated_rows_have_real_counts_and_identical_import_is_idempotent(self):
        self.assertEqual(self.store.import_csv(SOURCE, "other-name.csv"), self.import_id)
        state = self.state()
        self.assertEqual(len(state["imports"]), 1)
        self.assertEqual(len(state["entries"]), 3)
        self.assertEqual(sum(entry["count"] for entry in state["entries"]), 4)
        self.assertEqual(state["entries"][0]["count"], 2)
        self.assertEqual(state["entries"][0]["type"], "expense")
        self.assertEqual(state["entries"][0]["recipient"], "Alice")

    def test_context_edits_preserve_other_recipients_and_directions_and_undo(self):
        result = self.store.save([self.update()], self.allowed)
        context = [
            ("PLAČILO", "expense", "Alice"),
            ("PLAČILO", "expense", "Bob"),
            ("PLAČILO", "income", "Alice"),
        ]
        self.assertEqual(
            self.store.resolve(context, self.fingerprint, self.allowed),
            ["Groceries", "Unknown", "Unknown"],
        )
        self.assertEqual(
            self.cache.lookup(["PLAČILO"], self.fingerprint, self.allowed), {"PLAČILO": "Unknown"}
        )
        self.store.undo(result["batch_id"])
        self.assertEqual(
            self.store.resolve(context, self.fingerprint, self.allowed), ["Unknown"] * 3
        )
        with self.assertRaises(ReviewConflict):
            self.store.save([self.update(revision=0)], self.allowed)

    def test_invalid_and_stale_batches_roll_back_all_changes(self):
        with self.assertRaises(ValueError):
            self.store.save([self.update(), self.update("Bob", category="Invalid")], self.allowed)
        self.assertTrue(all(entry["revision"] == 0 for entry in self.state()["entries"]))
        first = self.store.save([self.update("Bob")], self.allowed)
        with self.assertRaises(ReviewConflict):
            self.store.save([self.update(), self.update("Bob", revision=0)], self.allowed)
        alice = next(
            entry for entry in self.state()["entries"] if entry["id"] == self.update()["id"]
        )
        self.assertEqual(alice["revision"], 0)
        self.store.save([self.update("Bob", category="Housing", revision=1)], self.allowed)
        with self.assertRaises(ReviewConflict):
            self.store.undo(first["batch_id"])

    def test_reviewed_unknown_is_separate_from_unresolved_unknown(self):
        self.store.save([self.update(category="Unknown")], self.allowed)
        entry = next(
            entry for entry in self.state()["entries"] if entry["id"] == self.update()["id"]
        )
        self.assertTrue(entry["reviewed"])
        self.assertFalse(entry["needs_review"])

    def test_migration_creates_recoverable_backup(self):
        backup_path = Path(str(self.cache.path) + ".pre-review-v1.bak")
        self.assertTrue(backup_path.is_file())
        with sqlite3.connect(backup_path) as db:
            self.assertEqual(
                db.execute("SELECT category FROM confirmed_categories").fetchone()[0], "Unknown"
            )
            self.assertIsNone(
                db.execute("SELECT name FROM sqlite_master WHERE name='review_groups'").fetchone()
            )

    def test_recategorization_and_new_imports_use_exact_rules_without_ai(self):
        self.store.save([self.update()], self.allowed)
        with (
            patch("app.main.category_cache", return_value=self.cache),
            patch("app.main.OpenAICategorizer") as ai,
        ):
            client = TestClient(app)
            response = client.post(
                "/api/recategorize/cache", files={"file": ("old.csv", SOURCE, "text/csv")}
            )
            self.assertEqual(response.status_code, 200)
            rows = list(
                csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";")
            )
            self.assertEqual(
                [row["category"] for row in rows], ["Groceries", "Groceries", "Unknown", "Unknown"]
            )
            fresh = "DOBRO;BREME;NAMEN;UDELEŽENEC - NAZIV\n;10,00;PLAČILO;Alice\n".encode("utf-8")
            classified = client.post(
                "/api/categorize", files={"file": ("fresh.csv", fresh, "text/csv")}
            )
            self.assertEqual(classified.status_code, 200)
            self.assertEqual(classified.headers["x-openai-api-calls"], "0")
            ai.assert_not_called()

    def test_api_conflicts_and_undo_are_explicit(self):
        with patch("app.main.category_cache", return_value=self.cache):
            client = TestClient(app)
            saved = client.post("/api/review/changes", json={"updates": [self.update()]})
            self.assertEqual(saved.status_code, 200)
            stale = client.post("/api/review/changes", json={"updates": [self.update()]})
            self.assertEqual(stale.status_code, 409)
            undo = client.post(f"/api/review/changes/{saved.json()['batch_id']}/undo")
            self.assertEqual(undo.json(), {"undone": 1})

    def test_reviewed_csv_import_allows_different_tags_for_different_contexts(self):
        source = (
            "tip;NAMEN;UDELEŽENEC - NAZIV;category\n"
            "breme;PLAČILO;Alice;Groceries\n"
            "breme;PLAČILO;Bob;Housing\n"
            "dobro;PLAČILO;Alice;Income\n"
        ).encode("utf-8")
        with patch("app.main.category_cache", return_value=self.cache):
            response = TestClient(app).post(
                "/api/cache/confirm", files={"file": ("reviewed.csv", source, "text/csv")}
            )
            self.assertEqual(response.json(), {"confirmed": 3})
        self.assertEqual(
            self.store.resolve(
                [
                    ("PLAČILO", "expense", "Alice"),
                    ("PLAČILO", "expense", "Bob"),
                    ("PLAČILO", "income", "Alice"),
                ],
                self.fingerprint,
                self.allowed,
            ),
            ["Groceries", "Housing", "Income"],
        )

    def test_missing_recipient_is_not_a_wildcard_and_unknown_source_tags_are_retained(self):
        blank = "tip;NAMEN;recipient;category\nbreme;PLAČILO;;Housing\n".encode("utf-8")
        identity = self.store.import_csv(blank, "blank.csv")
        update = self.update(recipient="", category="Housing")
        self.store.save([update], self.allowed)
        self.assertEqual(
            self.store.resolve(
                [("PLAČILO", "expense", ""), ("PLAČILO", "expense", "Alice")],
                self.fingerprint,
                self.allowed,
            ),
            ["Housing", "Unknown"],
        )
        state = self.store.state(self.fingerprint, self.allowed, identity)
        self.assertEqual(state["entries"][0]["imported_tags"], {"Housing": 1})
        self.assertEqual(state["entries"][0]["recipient"], "")


if __name__ == "__main__":
    unittest.main()
