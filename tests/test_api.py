import csv
import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.cache import CategoryCache
from app.main import app


class FakeCategorizer:
    def categorize_with_usage(self, descriptions, categories):
        usage = SimpleNamespace(
            api_calls=1,
            input_tokens=100,
            cached_input_tokens=20,
            cache_write_tokens=10,
            output_tokens=40,
            reasoning_tokens=5,
            total_tokens=140,
        )
        return SimpleNamespace(
            categories=[categories[0].name] * len(descriptions),
            usage=usage,
            model="gpt-6-luna",
            application_cache_hits=0,
            descriptions_sent=len(set(descriptions)),
            unique_descriptions=len(set(descriptions)),
            estimated_cost_usd=Decimal("0.00002845"),
        )


class ApiTests(unittest.TestCase):
    def test_frontend_serves_built_html_without_caching_the_entrypoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
            with patch("app.main.FRONTEND_DIR", root):
                response = TestClient(app).get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('<div id="root">', response.text)
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertIn("text/html", response.headers["content-type"])

    def test_frontend_missing_build_reports_setup_instruction(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("app.main.FRONTEND_DIR", Path(directory)):
                response = TestClient(app).get("/")
        self.assertEqual(response.status_code, 503)
        self.assertIn("npm run build", response.json()["detail"])

    def test_batch_edits_validate_before_saving_and_preserve_transaction_context(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = CategoryCache(Path(directory) / "cache.sqlite3")
            cache.confirm({"Shop": "Unknown", "Salary": "Unknown"})
            cache.store_context([("Shop", "expense", "Shop Ltd"), ("Salary", "income", "Employer")])
            with patch("app.main.category_cache", return_value=cache):
                client = TestClient(app)
                invalid = client.put(
                    "/api/cache/categories/batch",
                    json={
                        "updates": [
                            {"namen": "Shop", "category": "Groceries"},
                            {"namen": "Salary", "category": "Invalid"},
                        ]
                    },
                )
                self.assertEqual(invalid.status_code, 422)
                self.assertEqual(
                    cache.lookup(["Shop"], "unused", {"Unknown", "Groceries"}), {"Shop": "Unknown"}
                )
                saved = client.put(
                    "/api/cache/categories/batch",
                    json={
                        "updates": [
                            {"namen": "Shop", "category": "Groceries"},
                            {"namen": "Salary", "category": "Income"},
                        ]
                    },
                )
                self.assertEqual(saved.json(), {"saved": 2})
                state = client.get("/api/cache/categories").json()
                entries = {entry["namen"]: entry for entry in state["entries"]}
                self.assertEqual(entries["Shop"]["type"], "expense")
                self.assertEqual(entries["Salary"]["type"], "income")
                self.assertEqual(entries["Shop"]["recipient"], "Shop Ltd")
                self.assertEqual(
                    {entry["namen"]: entry["category"] for entry in state["entries"]},
                    {"Shop": "Groceries", "Salary": "Income"},
                )

    def test_upload_returns_categorized_csv(self):
        source = "DATUM;DOBRO;BREME;NAMEN\r\n22.04.2026;;1,18;SPAR KOPER 2\r\n".encode("cp1250")
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("app.main.OpenAICategorizer", return_value=FakeCategorizer()),
            patch(
                "app.main.category_cache",
                return_value=CategoryCache(Path(directory) / "cache.sqlite3"),
            ),
        ):
            response = TestClient(app).post(
                "/api/categorize",
                files={"file": ("bank.csv", source, "text/csv")},
                data={"categories": '["Groceries","Other"]'},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn('filename="bank-categorized.csv"', response.headers["content-disposition"])
        rows = list(
            csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";")
        )
        self.assertEqual(rows[0]["tip"], "breme")
        self.assertEqual(rows[0]["znesek"], "1,18")
        self.assertEqual(rows[0]["category"], "Groceries")
        self.assertNotIn("DOBRO", rows[0])
        self.assertNotIn("BREME", rows[0])
        self.assertEqual(response.headers["x-openai-total-tokens"], "140")
        self.assertEqual(response.headers["x-estimated-cost-usd"], "0.00002845")
        self.assertEqual(response.headers["x-openai-reasoning-tokens"], "5")

    def test_reviewed_csv_confirms_mappings(self):
        reviewed = "NAMEN;category\r\nSPAR KOPER 2;Groceries\r\nKAVA;Dining\r\n".encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            cache = CategoryCache(Path(directory) / "cache.sqlite3")
            with patch("app.main.category_cache", return_value=cache):
                response = TestClient(app).post(
                    "/api/cache/confirm",
                    files={"file": ("reviewed.csv", reviewed, "text/csv")},
                )
            result = cache.lookup(["spar koper 2", "KAVA"], "unused", {"Groceries", "Dining"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"confirmed": 2})
        self.assertEqual(result, {"spar koper 2": "Groceries", "KAVA": "Dining"})

    def test_recategorizes_prior_csv_from_confirmed_cache_without_ai(self):
        reviewed = "DATUM;NAMEN;category\r\n22.04.2026;SPAR KOPER;Old\r\n23.04.2026;MYSTERY;Old\r\n".encode(
            "utf-8"
        )
        with tempfile.TemporaryDirectory() as directory:
            cache = CategoryCache(Path(directory) / "cache.sqlite3")
            cache.confirm({"SPAR KOPER": "Groceries"})
            with patch("app.main.category_cache", return_value=cache):
                response = TestClient(app).post(
                    "/api/recategorize/cache",
                    files={"file": ("old-categorized.csv", reviewed, "text/csv")},
                )
        rows = list(
            csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(rows[0]["category"], "Groceries")
        self.assertEqual(rows[1]["category"], "Unknown")
        self.assertEqual(response.headers["x-application-cache-hits"], "1")


if __name__ == "__main__":
    unittest.main()
