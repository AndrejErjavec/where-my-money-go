import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.insights import Cell, build_overview
from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.tag_store import TagStore
from tests.test_ledger_api import HEADER, Provider

TODAY = date(2026, 6, 15)


def cell(month, direction, minor, category="food"):
    return Cell(month, direction, category, category.title() if category else "Untagged", minor)


def overview(cells, *, first=date(2026, 1, 1), last=date(2026, 6, 10), period="3", month=None):
    return build_overview(cells, first, last, period=period, change_month=month, today=TODAY)


def monthly(spent):
    return [cell(f"2026-{month:02d}", "expense", minor) for month, minor in spent.items()]


class InsightRuleTests(unittest.TestCase):
    def test_unfinished_month_is_charted_but_not_averaged(self):
        result = overview(monthly({1: 100, 2: 200, 3: 300, 4: 400, 5: 500, 6: 7}))
        self.assertEqual(
            [m.month for m in result.months], ["2026-03", "2026-04", "2026-05", "2026-06"]
        )
        self.assertEqual([m.partial for m in result.months], [False, False, False, True])
        self.assertEqual((result.current.months, result.current.average_expenses), (3, "4.00"))

    def test_first_and_last_data_months_with_large_gaps_are_partial(self):
        result = overview(
            monthly({1: 100, 2: 200, 3: 300}),
            first=date(2026, 1, 20),
            last=date(2026, 3, 10),
            period="all",
        )
        self.assertEqual([m.partial for m in result.months], [True, False, True])
        self.assertEqual(result.current.average_expenses, "2.00")

    def test_a_month_without_data_is_a_gap_not_a_zero(self):
        result = overview(monthly({1: 100, 3: 300}), last=date(2026, 3, 31), period="all")
        self.assertEqual([m.has_data for m in result.months], [True, False, True])
        self.assertEqual(result.current.average_expenses, "2.00")

    def test_previous_period_needs_the_same_number_of_finished_months(self):
        full = overview(monthly({m: m * 100 for m in range(1, 6)}), period="3")
        self.assertIsNone(full.previous)  # Only January and February precede March.
        six = [cell(f"2025-{m:02d}", "expense", 100) for m in (10, 11, 12)]
        result = overview(
            six + monthly({1: 200, 2: 200, 3: 200}),
            first=date(2025, 10, 1),
            last=date(2026, 3, 31),
        )
        self.assertEqual(result.previous.average_expenses, "1.00")
        self.assertEqual(result.current.average_expenses, "2.00")

    def test_savings_rate_and_rounding(self):
        cells = [
            cell("2026-04", "income", 300, "pay"),
            cell("2026-04", "expense", 100),
            cell("2026-05", "expense", 101),
        ]
        result = overview(cells, first=date(2026, 4, 1), last=date(2026, 5, 31))
        self.assertEqual(result.current.average_expenses, "1.01")  # 100.5 rounds up.
        self.assertEqual((result.current.net, result.current.savings_rate), ("0.99", "33.0"))
        self.assertIsNone(overview(monthly({5: 100}), first=date(2026, 5, 1)).current.savings_rate)

    def test_change_compares_latest_finished_month_with_up_to_three_before_it(self):
        cells = monthly({1: 900, 2: 100, 3: 200, 4: 300, 5: 500, 6: 1})
        cells.append(cell("2026-02", "expense", 300, "travel"))
        result = overview(cells)
        change = result.change
        self.assertEqual(change.month, "2026-05")
        self.assertEqual(change.baseline_months, ("2026-02", "2026-03", "2026-04"))
        self.assertEqual(
            (change.current, change.average, change.difference), ("5.00", "3.00", "2.00")
        )
        self.assertEqual(
            [(c.category_name, c.difference) for c in change.categories],
            [("Food", "3.00"), ("Travel", "-1.00")],
        )
        self.assertEqual(overview(cells, month="2026-03").change.month, "2026-03")
        self.assertEqual(overview(cells, month="2020-01").change.month, "2026-05")

    def test_untagged_share_and_empty_ledger(self):
        cells = monthly({5: 300}) + [cell("2026-05", "expense", 100, None)]
        result = overview(cells, first=date(2026, 5, 1))
        self.assertEqual((result.untagged, result.untagged_share), ("1.00", "25.0"))
        empty = build_overview([], None, None, period="12", change_month=None, today=TODAY)
        self.assertEqual((empty.months, empty.current, empty.change), ((), None, None))


def row(day, income, expense, namen, merchant):
    return f"TEST-ACCOUNT;{day};{income};{expense};{namen};EUR;{merchant}\n"


ROWS = "".join(
    (
        row("01.03.2025", "1000,00", "", "SALARY", "Employer"),
        row("02.03.2025", "", "10,00", "BREAD", "Bakery"),
        row("03.03.2025", "", "20,00", "CAKE", "BAKERY"),
        row("04.03.2025", "", "500,00", "TO SAVINGS", "Myself"),
        row("05.03.2025", "", "40,00", "SHOES", "Shoe shop"),
        row("06.03.2025", "40,00", "", "SHOES BACK", "Shoe shop"),
        row("07.03.2025", "", "5,00", "PENDING", "POS terminal"),
        row("31.03.2025", "", "3,00", "FEE", ""),
    )
)


class InsightApiTests(unittest.TestCase):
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
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", (HEADER + ROWS).encode(), "text/csv")},
            data={"classify": "false"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)

    def get(self, path, **params):
        response = self.client.get(f"/api/ledger/{path}", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def entry(self, namen):
        entries = self.get("transactions")["entries"]
        return next(e for e in entries if e["namen"] == namen)

    def test_totals_match_dashboard_rules_without_calling_the_provider(self):
        savings = self.entry("TO SAVINGS")
        response = self.client.put(
            f"/api/ledger/transactions/{savings['id']}/transfer",
            json={"is_internal_transfer": True, "expected_revision": 0},
        )
        self.assertEqual(response.status_code, 200, response.text)
        shoes, back = self.entry("SHOES"), self.entry("SHOES BACK")
        response = self.client.post(
            f"/api/ledger/transactions/{shoes['id']}/returns",
            json={"amount": "40.00", "return_transaction_id": back["id"], "expected_revision": 0},
        )
        self.assertEqual(response.status_code, 201, response.text)
        calls = len(self.provider.calls)

        insights = self.get("insights", period="all")
        dashboard = self.get("dashboard")

        self.assertEqual(len(self.provider.calls), calls)
        [month] = insights["months"]
        self.assertEqual(month["month"], "2025-03")
        self.assertEqual((month["income"], month["expenses"]), ("1000.00", "38.00"))
        self.assertEqual(
            (month["income"], month["expenses"]), (dashboard["income"], dashboard["expenses"])
        )
        self.assertEqual(
            insights["merchants"],
            [{"name": "Bakery", "amount": "30.00", "count": 2, "average": "15.00"}],
        )
        # The placeholder terminal and the row without a counterparty are not merchants.
        self.assertEqual(
            (insights["unattributed_amount"], insights["unattributed_count"]), ("8.00", 2)
        )
        self.assertEqual(
            [e["namen"] for e in insights["largest"]], ["CAKE", "BREAD", "PENDING", "FEE"]
        )
        self.assertEqual(insights["untagged_share"], "100.0")

    def test_merchant_filter_is_exact_and_matches_the_ranking(self):
        listed = self.get("dashboard", counterparty="bakery", direction="expense")
        self.assertEqual({e["namen"] for e in listed["transactions"]["entries"]}, {"BREAD", "CAKE"})
        self.assertEqual(listed["expenses"], "30.00")
        self.assertEqual(self.get("dashboard", counterparty="Bake")["transactions"]["total"], 0)

    def test_rejects_unknown_period_and_month(self):
        for params in ({"period": "2"}, {"month": "2025-13"}, {"month": "march"}):
            response = self.client.get("/api/ledger/insights", params=params)
            self.assertEqual(response.status_code, 422, params)


if __name__ == "__main__":
    unittest.main()
