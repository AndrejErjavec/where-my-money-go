import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.csv_service import parse_and_transform, parse_transaction_context, parse_transactions
from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.negative_breme_repair import RepairError, repair
from app.tag_store import TagStore
from tests.test_ledger_api import HEADER, Provider


def row(day, income, expense, namen):
    return f"TEST-ACCOUNT;{day}.04.2026;{income};{expense};{namen};EUR;Merchant\n"


STORNO = row("10", "", "-20,00", "STORNO")
BREAD = row("11", "", "3,00", "BREAD")


def csv(*rows):
    return (HEADER + "".join(rows)).encode()


def old_rule():
    """Import the way the app did before the rule: the sign stayed on an expense."""

    def parse(raw):
        from dataclasses import replace

        return [
            replace(t, direction="expense", amount_minor=-t.amount_minor)
            if t.original_amount.startswith("-")
            else t
            for t in parse_transactions(raw)
        ]

    return patch("app.import_service.parse_transactions", parse)


class NegativeBremeParsingTests(unittest.TestCase):
    def test_negative_debit_is_income_and_keeps_the_original_text(self):
        storno, bread, zero = parse_transactions(csv(STORNO, BREAD, row("12", "", "-0,00", "ZERO")))
        self.assertEqual((storno.direction, storno.amount_minor), ("income", 2000))
        self.assertEqual(storno.original_amount, "-20,00")
        self.assertEqual((bread.direction, bread.amount_minor), ("expense", 300))
        self.assertEqual(zero.direction, "expense")

    def test_negative_credit_is_unchanged(self):
        [credit] = parse_transactions(csv(row("10", "-5,00", "", "REVERSAL")))
        self.assertEqual((credit.direction, credit.amount_minor), ("income", -500))

    def test_legacy_parsers_follow_the_same_rule(self):
        [transformed] = parse_and_transform(csv(STORNO)).rows
        self.assertEqual((transformed["tip"], transformed["znesek"]), ("dobro", "20,00"))
        self.assertEqual(parse_transaction_context(csv(STORNO))[0][1], "income")


class NegativeBremeLedgerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "synthetic.sqlite3"
        self.service = LedgerService(TagStore(self.path), Provider())
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def upload(self, *rows):
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", csv(*rows), "text/csv")},
            data={"classify": "false"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)

    def entries(self):
        return self.client.get("/api/ledger/transactions").json()["entries"]

    def entry(self, namen):
        return next(e for e in self.entries() if e["namen"] == namen)

    def backups(self):
        return list(self.path.parent.glob("*.before-negative-breme-*"))

    def test_report_only_by_default(self):
        with old_rule():
            self.upload(STORNO, BREAD)
        report = repair(self.path)
        self.assertEqual((report.found, report.changed, report.backup), (1, 0, None))
        self.assertEqual(self.entry("STORNO")["direction"], "expense")
        self.assertEqual(self.backups(), [])

    def test_apply_changes_only_negative_expenses_and_backs_up_first(self):
        with old_rule():
            self.upload(STORNO, BREAD)
        report = repair(self.path, apply=True)
        self.assertEqual((report.changed, report.skipped_with_returns), (1, 0))
        storno = self.entry("STORNO")
        self.assertEqual((storno["direction"], storno["amount"]), ("income", "20.00"))
        self.assertEqual(self.entry("BREAD")["direction"], "expense")
        with closing(sqlite3.connect(report.backup)) as copy:
            self.assertEqual(
                copy.execute(
                    "SELECT direction,amount_minor FROM transactions WHERE namen='STORNO'"
                ).fetchone(),
                ("expense", -2000),
            )
        self.assertEqual(report.backup.stat().st_mode & 0o777, 0o600)
        again = repair(self.path, apply=True)
        self.assertEqual((again.found, again.backup), (0, None))

        # A later overlapping export recognises the repaired row.
        self.upload(STORNO, BREAD, row("13", "", "1,00", "NEW"))
        self.assertEqual(len(self.entries()), 3)

    def test_overlapping_import_before_the_repair_adds_no_duplicate(self):
        with old_rule():
            self.upload(STORNO)
        self.upload(STORNO, BREAD)
        self.assertEqual(len(self.entries()), 2)

    def test_deleted_transactions_stay_deleted(self):
        with old_rule():
            self.upload(STORNO)
        response = self.client.delete(f"/api/ledger/transactions/{self.entry('STORNO')['id']}")
        self.assertEqual(response.status_code, 204, response.text)
        self.upload(STORNO, BREAD)
        self.assertEqual([e["namen"] for e in self.entries()], ["BREAD"])

    def test_category_from_an_expense_rule_survives(self):
        with old_rule():
            self.upload(STORNO)
        groups = self.client.get("/api/ledger/review/groups").json()
        [group] = groups["entries"]
        response = self.client.post(
            "/api/ledger/review/changes",
            json={
                "taxonomy_version": groups["taxonomy_version"],
                "edits": [
                    {"id": group["id"], "revision": group["revision"], "category": "Groceries"}
                ],
            },
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        self.assertEqual(self.entry("STORNO")["tag"]["source"], "exact_rule")

        report = repair(self.path, apply=True)

        self.assertEqual(report.categories_kept, 1)
        tag = self.entry("STORNO")["tag"]
        self.assertEqual(
            (tag["category_name"], tag["source"], tag["reviewed"]), ("Groceries", "override", True)
        )

    def test_rows_with_recorded_returns_are_left_for_the_user(self):
        with old_rule():
            self.upload(STORNO)
        storno = self.entry("STORNO")
        response = self.client.post(
            f"/api/ledger/transactions/{storno['id']}/returns",
            json={"amount": "5.00", "expected_revision": 0},
        )
        self.assertEqual(response.status_code, 201, response.text)
        report = repair(self.path, apply=True)
        self.assertEqual((report.found, report.skipped_with_returns, report.changed), (1, 1, 0))
        self.assertEqual(self.entry("STORNO")["direction"], "expense")

    def test_missing_database_is_not_created(self):
        missing = self.path.with_name("missing.sqlite3")
        with self.assertRaises(RepairError):
            repair(missing, apply=True)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
