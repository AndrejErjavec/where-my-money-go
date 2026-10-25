import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.cache import CategoryCache
from app.categorizer import OpenAICategorizer


class FakeResponses:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        items = json.loads(kwargs["input"])["items"]
        return SimpleNamespace(
            output_text=json.dumps(
                {"items": [{"id": item["id"], "category": "Groceries"} for item in items]}
            )
        )


class CacheTests(unittest.TestCase):
    def test_context_aggregates_directions_and_recipients_and_survives_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cache.sqlite3"
            cache = CategoryCache(path)
            cache.confirm({"Transfer": "Unknown"})
            cache.store_context(
                [
                    ("Transfer", "expense", "Alice"),
                    ("TRANSFER", "income", "Bob"),
                    ("Transfer", "expense", "Alice"),
                ]
            )
            cache.confirm({"Transfer": "Transfers"})
            entries = CategoryCache(path).list_categories("unused", {"Transfers"}, "Unknown")
        self.assertEqual(entries[0].type, "both")
        self.assertEqual(entries[0].recipient, "Alice; Bob")

    def test_ai_results_are_reused_and_confirmed_results_override(self):
        taxonomy = [
            {"name": "Groceries", "description": "Food for home", "examples": ["SPAR"]},
            {"name": "Dining", "description": "Prepared food", "examples": ["cafe"]},
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache = CategoryCache(Path(directory) / "cache.sqlite3")
            responses = FakeResponses()
            categorizer = OpenAICategorizer(
                client=SimpleNamespace(responses=responses), model="test", cache=cache
            )

            first = categorizer.categorize(["SPAR", "SPAR"], taxonomy)
            second_result = categorizer.categorize_with_usage([" spar "], taxonomy)
            second = second_result.categories
            cache.confirm({"SPAR": "Dining"})
            confirmed = categorizer.categorize(["spar"], taxonomy)

        self.assertEqual(first, ["Groceries", "Groceries"])
        self.assertEqual(second, ["Groceries"])
        self.assertEqual(second_result.usage.api_calls, 0)
        self.assertEqual(str(second_result.estimated_cost_usd), "0")
        self.assertEqual(confirmed, ["Dining"])
        self.assertEqual(len(responses.calls), 1)

    def test_taxonomy_change_does_not_reuse_ai_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = CategoryCache(Path(directory) / "cache.sqlite3")
            responses = FakeResponses()
            categorizer = OpenAICategorizer(
                client=SimpleNamespace(responses=responses), model="test", cache=cache
            )
            base = ["Groceries", "Dining"]
            categorizer.categorize(["SPAR"], base)
            categorizer.categorize(
                ["SPAR"],
                [
                    {"name": "Groceries", "description": "Only supermarkets", "examples": ["SPAR"]},
                    {"name": "Dining", "description": "Restaurants", "examples": ["cafe"]},
                ],
            )

        self.assertEqual(len(responses.calls), 2)

    def test_lists_unknown_confirmed_entries_first(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = CategoryCache(Path(directory) / "cache.sqlite3")
            cache.confirm({"Coffee": "Cafés / bars", "Unclear merchant": "Unknown"})
            entries = cache.list_categories("unused", {"Cafés / bars", "Unknown"}, "Unknown")

        self.assertEqual([entry.category for entry in entries], ["Unknown", "Cafés / bars"])
        self.assertEqual(entries[0].source, "confirmed")


if __name__ == "__main__":
    unittest.main()
