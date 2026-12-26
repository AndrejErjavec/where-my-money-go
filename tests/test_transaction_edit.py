import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.tag_store import TagStore
from tests.test_ledger_api import CAFE, HEADER, SHOP, Provider


class TransactionEditTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.provider = Provider()
        self.service = LedgerService(TagStore(Path(directory.name) / "s.sqlite3"), self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.service.upload((HEADER + SHOP + SHOP + CAFE).encode(), classify=False)
        self.target = next(e for e in self.service.history().entries if e.namen == "SHOP")
        self.url = f"/api/ledger/transactions/{self.target.id}"

    def context(self):
        return self.client.get(f"{self.url}/category-context").json()

    def body(self, **overrides):
        context = self.context()
        body = {
            "name": {"display_name": "Weekly groceries", "expected_revision": 0},
            "category": {
                "category": context["categories"][0],
                "group_revision": context["group"]["revision"],
                "taxonomy_version": context["taxonomy_version"],
            },
            "transfer": {"is_internal_transfer": True, "expected_revision": 0},
        }
        body.update(overrides)
        return body

    def entries(self):
        return {e.id: e for e in self.service.history().entries}

    def test_saves_all_changes_with_category_shared_and_the_rest_individual(self):
        body = self.body()
        response = self.client.put(self.url, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["display_name"], "Weekly groceries")
        self.assertTrue(response.json()["is_internal_transfer"])
        shops = [e for e in self.entries().values() if e.namen == "SHOP"]
        self.assertEqual(
            {e.tag.category_name for e in shops if e.tag}, {body["category"]["category"]}
        )
        self.assertEqual(len(shops), 2)
        self.assertEqual(sum(e.is_internal_transfer for e in shops), 1)
        self.assertEqual(sum(e.display_name is not None for e in shops), 1)
        self.assertEqual(self.provider.calls, [])

    def test_omitted_parts_stay_unchanged(self):
        response = self.client.put(
            self.url, json={"transfer": {"is_internal_transfer": True, "expected_revision": 0}}
        )
        self.assertEqual(response.status_code, 200, response.text)
        entry = self.entries()[self.target.id]
        self.assertIsNone(entry.display_name)
        self.assertEqual(entry.tag, self.target.tag)

    def test_any_stale_or_invalid_part_saves_nothing(self):
        before = self.entries()
        context = self.context()
        category = self.body()["category"]
        cases = [
            (409, {"name": {"display_name": "x", "expected_revision": 5}}),
            (409, {"transfer": {"is_internal_transfer": True, "expected_revision": 5}}),
            (409, {"category": {**category, "group_revision": "0" * 64}}),
            (409, {"category": {**category, "taxonomy_version": "old"}}),
            (422, {"category": {**category, "category": "Not a category"}}),
            (422, {"name": {"display_name": "two\nlines", "expected_revision": 0}}),
        ]
        for status, override in cases:
            with self.subTest(override=override):
                response = self.client.put(self.url, json=self.body(**override))
                self.assertEqual(response.status_code, status, response.text)
                self.assertEqual(self.entries(), before)
                self.assertEqual(self.context(), context)

    def test_empty_and_unknown_transaction(self):
        self.assertEqual(self.client.put(self.url, json={}).status_code, 422)
        response = self.client.put("/api/ledger/transactions/missing", json=self.body())
        self.assertEqual(response.status_code, 404, response.text)


if __name__ == "__main__":
    unittest.main()
