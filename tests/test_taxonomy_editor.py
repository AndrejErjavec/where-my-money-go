import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from app.category_colors import assign_distinct, legacy_color, next_free_color
from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.tag_store import TagStore
from tests.test_ledger_api import CAFE, HEADER, INCOME, SHOP, Provider


class ColorRuleTests(unittest.TestCase):
    def test_existing_chart_colors_are_kept_and_collisions_get_distinct_colors(self):
        names = ["Housing", "Phone / internet", "Reimbursements / refunds", "Unknown", "Transfers"]
        colors = assign_distinct(names)
        self.assertEqual(colors[:2], [legacy_color("Housing"), legacy_color("Phone / internet")])
        self.assertEqual(len(set(colors)), len(names))
        self.assertEqual(assign_distinct(names), colors)

    def test_new_colors_never_repeat_even_beyond_the_palette(self):
        used: list[str] = []
        for _ in range(60):
            used.append(next_free_color(used))
        self.assertEqual(len(set(used)), 60)


class TaxonomyEditorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = TagStore(Path(directory.name) / "synthetic.sqlite3")
        self.provider = Provider()
        self.service = LedgerService(self.store, self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def upload(self, rows, classify="false"):
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", (HEADER + rows).encode(), "text/csv")},
            data={"classify": classify},
        )
        self.assertIn(response.status_code, (200, 201), response.text)

    def taxonomy(self):
        response = self.client.get("/api/ledger/taxonomy")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def put(self, taxonomy, categories, **extra):
        return self.client.put(
            "/api/ledger/taxonomy",
            json={"expected_revision": taxonomy["revision"], "categories": categories, **extra},
        )

    @staticmethod
    def payload(taxonomy, **overrides):
        """The unchanged category list, with per-name replacements; None deletes."""
        rows = []
        for c in taxonomy["categories"]:
            change = overrides.get(c["name"], {})
            if change is None:
                continue
            rows.append(
                {
                    "id": c["id"],
                    "name": c["name"],
                    "description": c["description"],
                    "examples": c["examples"],
                    "color": c["color"],
                    **change,
                }
            )
        return rows

    def groups(self):
        entries = self.client.get("/api/ledger/review/groups").json()["entries"]
        return {g["namen"]: g for g in entries}

    def confirm(self, name, category):
        listing = self.client.get("/api/ledger/review/groups").json()
        group = next(g for g in listing["entries"] if g["namen"] == name)
        response = self.client.post(
            "/api/ledger/review/changes",
            json={
                "taxonomy_version": listing["taxonomy_version"],
                "edits": [{"id": group["id"], "revision": group["revision"], "category": category}],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def query(self, sql, *params):
        with closing(self.store.ledger.connect()) as db:
            return db.execute(sql, params).fetchall()

    def test_every_category_gets_a_distinct_persistent_color(self):
        first = self.taxonomy()
        colors = [c["color"] for c in first["categories"]]
        self.assertEqual(len(set(colors)), len(colors))
        by_name = {c["name"]: c["color"] for c in first["categories"]}
        self.assertEqual(by_name["Housing"], legacy_color("Housing"))
        self.assertEqual(self.taxonomy()["categories"], first["categories"])

    def test_recoloring_does_not_create_a_revision_or_invalidate_tags(self):
        self.upload(SHOP + CAFE, classify="true")
        calls = len(self.provider.calls)
        before = self.taxonomy()
        rows = self.payload(before, Housing={"color": "#010203"})
        response = self.put(before, rows)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["changed"])
        self.assertEqual(body["taxonomy"]["revision"], before["revision"])
        self.assertEqual(
            next(c for c in body["taxonomy"]["categories"] if c["name"] == "Housing")["color"],
            "#010203",
        )
        self.assertEqual(self.groups()["SHOP"]["untagged_count"], 0)
        self.assertEqual(len(self.provider.calls), calls)

    def test_rename_keeps_identity_decisions_and_ai_tags_without_provider_calls(self):
        self.upload(SHOP + CAFE, classify="true")
        calls = len(self.provider.calls)
        self.confirm("SHOP", "Groceries")
        taxonomy = self.taxonomy()
        rows = self.payload(
            taxonomy,
            Groceries={"name": "Food at home"},
            **{"Bank fees": {"name": "Fees"}},
        )
        response = self.put(taxonomy, rows)
        self.assertEqual(response.status_code, 200, response.text)
        after = response.json()["taxonomy"]
        ids = {c["name"]: c["id"] for c in taxonomy["categories"]}
        renamed = {c["name"]: c["id"] for c in after["categories"]}
        self.assertEqual(renamed["Food at home"], ids["Groceries"])
        self.assertEqual(renamed["Fees"], ids["Bank fees"])
        groups = self.groups()
        self.assertEqual(
            (groups["SHOP"]["category"], groups["SHOP"]["reviewed"]), ("Food at home", True)
        )
        self.assertEqual(groups["CAFE"]["category"], "Fees")
        self.assertEqual(groups["CAFE"]["untagged_count"], 0)
        self.assertEqual(len(self.provider.calls), calls)

    def test_adding_a_category_keeps_tags_and_assigns_an_unused_color(self):
        self.upload(SHOP + CAFE, classify="true")
        calls = len(self.provider.calls)
        before = self.taxonomy()
        rows = self.payload(before)
        rows.append({"name": "Travel", "description": "Trips and holidays.", "examples": ["hotel"]})
        response = self.put(before, rows)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(body["added"]), 1)
        added = next(c for c in body["taxonomy"]["categories"] if c["name"] == "Travel")
        self.assertEqual(added["id"], body["added"][0])
        self.assertNotIn(added["color"], [c["color"] for c in before["categories"]])
        self.assertEqual(self.groups()["CAFE"]["untagged_count"], 0)
        self.assertEqual(len(self.provider.calls), calls)

    def test_changed_definition_drops_copied_suggestions_for_that_category(self):
        self.upload(CAFE, classify="true")
        before = self.taxonomy()
        rows = self.payload(before, **{"Bank fees": {"description": "A different meaning."}})
        self.assertEqual(self.put(before, rows).status_code, 200)
        self.assertEqual(self.groups()["CAFE"]["untagged_count"], 1)

    def test_delete_clears_human_decisions_to_unknown_and_records_them(self):
        self.upload(SHOP + CAFE + INCOME, classify="true")
        self.confirm("SHOP", "Groceries")
        taxonomy = self.taxonomy()
        rows = self.payload(taxonomy, Groceries=None, **{"Bank fees": None})
        response = self.put(taxonomy, rows)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual({r["name"] for r in body["removed"]}, {"Groceries", "Bank fees"})
        self.assertGreaterEqual(body["cleared_decisions"], 1)
        groups = self.groups()
        self.assertFalse(groups["SHOP"]["reviewed"])
        self.assertTrue(groups["SHOP"]["needs_review"])
        self.assertTrue(groups["CAFE"]["needs_review"])
        log = self.query("SELECT removed_json FROM taxonomy_change_log")
        self.assertEqual(len(log), 1)
        self.assertIn("Groceries", log[0][0])
        self.assertEqual(
            self.query("SELECT COUNT(*) FROM categories")[0][0], len(taxonomy["categories"])
        )

    def test_retag_unknown_asks_only_for_unknown_descriptions_and_keeps_human_decisions(self):
        self.upload(SHOP + CAFE + INCOME, classify="true")
        self.confirm("PAY", "Income")
        taxonomy = self.taxonomy()
        self.put(taxonomy, self.payload(taxonomy, Groceries=None, **{"Bank fees": None}))
        self.provider.calls.clear()
        current = self.taxonomy()
        preview = self.client.get("/api/ledger/taxonomy/retag-preview", params={"scope": "unknown"})
        self.assertEqual(preview.json()["descriptions"], 2)
        result = self.client.post(
            "/api/ledger/taxonomy/retag",
            json={"taxonomy_version": current["version_id"], "scope": "unknown"},
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.provider.calls, [["CAFE", "SHOP"]])
        self.assertEqual(result.json()["pending_count"], 0)
        groups = self.groups()
        self.assertEqual(groups["PAY"]["category"], "Income")
        self.assertTrue(groups["PAY"]["reviewed"])
        self.assertEqual(groups["SHOP"]["untagged_count"], 0)

    def test_retag_all_reasks_only_copied_ai_tags_and_makes_progress(self):
        self.upload(SHOP + CAFE + INCOME, classify="true")
        self.confirm("PAY", "Income")
        taxonomy = self.taxonomy()
        rows = self.payload(taxonomy)
        rows.insert(0, {"name": "Aaa new", "description": "Sorts first.", "examples": []})
        self.put(taxonomy, rows)
        self.provider.calls.clear()
        current = self.taxonomy()
        body = {"taxonomy_version": current["version_id"], "scope": "all"}
        first = self.client.post("/api/ledger/taxonomy/retag", json=body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.provider.calls, [["CAFE", "SHOP"]])
        self.assertEqual(self.groups()["CAFE"]["category"], "Aaa new")
        self.assertEqual(self.groups()["PAY"]["category"], "Income")
        again = self.client.post("/api/ledger/taxonomy/retag", json=body).json()
        self.assertEqual(again["classification"]["api_calls"], 0)
        self.assertEqual(len(self.provider.calls), 1)

    def test_retag_failure_keeps_existing_tags(self):
        self.upload(CAFE, classify="true")
        taxonomy = self.taxonomy()
        rows = self.payload(taxonomy)
        rows.append({"name": "Travel", "description": "Trips.", "examples": []})
        self.put(taxonomy, rows)
        self.provider.fail = True
        current = self.taxonomy()
        result = self.client.post(
            "/api/ledger/taxonomy/retag",
            json={"taxonomy_version": current["version_id"], "scope": "all"},
        ).json()
        self.assertEqual(result["classification"]["status"], "failed")
        self.assertEqual(self.groups()["CAFE"]["untagged_count"], 0)

    def test_invalid_edits_are_rejected_without_changes(self):
        taxonomy = self.taxonomy()
        rows = self.payload(taxonomy)
        stale = self.client.put(
            "/api/ledger/taxonomy",
            json={"expected_revision": taxonomy["revision"] + 1, "categories": rows},
        )
        self.assertEqual(stale.status_code, 409)
        duplicate = [*rows, {"name": "housing", "description": "Dupe.", "examples": []}]
        self.assertEqual(self.put(taxonomy, duplicate).status_code, 422)
        self.assertEqual(self.put(taxonomy, self.payload(taxonomy, Unknown=None)).status_code, 422)
        renamed = self.payload(taxonomy, Unknown={"name": "Other"})
        self.assertEqual(self.put(taxonomy, renamed).status_code, 422)
        bad = self.payload(taxonomy, Housing={"color": "red"})
        self.assertEqual(self.put(taxonomy, bad).status_code, 422)
        self.assertEqual(self.taxonomy()["revision"], taxonomy["revision"])

    def test_retag_rejects_a_stale_taxonomy_version(self):
        response = self.client.post(
            "/api/ledger/taxonomy/retag", json={"taxonomy_version": "stale", "scope": "all"}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.provider.calls, [])


if __name__ == "__main__":
    unittest.main()
