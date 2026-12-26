import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ledger_api import get_ledger_service
from app.ledger_service import LedgerService
from app.main import app
from app.migrations.runner import MIGRATIONS
from app.tag_store import TagStore
from tests.test_ledger_api import HEADER, Provider


def row(date, income, expense, namen, merchant="Synthetic merchant"):
    return f"TEST-ACCOUNT;{date};{income};{expense};{namen};EUR;{merchant}\n"


SHOES = row("10.04.2026", "", "100,00", "SHOES")
CAFE = row("11.04.2026", "", "2,50", "CAFE")
REFUND = row("20.04.2026", "30,00", "", "SHOES REFUND")
BIG_REFUND = row("21.04.2026", "150,00", "", "BIG REFUND")


class TransactionReturnTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "synthetic.sqlite3"
        self.store = TagStore(self.path)
        self.provider = Provider()
        self.service = LedgerService(self.store, self.provider)
        app.dependency_overrides[get_ledger_service] = lambda: self.service
        self.addCleanup(app.dependency_overrides.pop, get_ledger_service)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def upload(self, rows):
        response = self.client.post(
            "/api/ledger/imports",
            files={"file": ("synthetic.csv", (HEADER + rows).encode(), "text/csv")},
            data={"classify": "false"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)

    def entries(self, **params):
        return self.client.get("/api/ledger/transactions", params=params).json()["entries"]

    def entry(self, namen):
        return next(e for e in self.entries() if e["namen"] == namen)

    def dashboard(self, **params):
        response = self.client.get("/api/ledger/dashboard", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def listed(self, **params):
        return [e["namen"] for e in self.dashboard(**params)["transactions"]["entries"]]

    def view(self, purchase):
        return self.client.get(f"/api/ledger/transactions/{purchase['id']}/returns").json()

    def add(self, purchase, amount, source=None, revision=None):
        return self.client.post(
            f"/api/ledger/transactions/{purchase['id']}/returns",
            json={
                "amount": amount,
                "return_transaction_id": source["id"] if source else None,
                "expected_revision": self.view(purchase)["returns_revision"]
                if revision is None
                else revision,
            },
        )

    def remove(self, purchase, return_id, revision):
        return self.client.delete(
            f"/api/ledger/transactions/{purchase['id']}/returns/{return_id}",
            params={"expected_revision": revision},
        )

    def test_a_typed_partial_return_reduces_the_expense_only(self):
        self.upload(SHOES + CAFE)
        shoes = self.entry("SHOES")
        saved = self.add(shoes, "30.00")
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(
            (saved.json()["returned_amount"], saved.json()["remaining_amount"]), ("30.00", "70.00")
        )
        entry = self.entry("SHOES")
        self.assertEqual(
            (entry["amount"], entry["returned_amount"], entry["net_amount"]),
            ("100.00", "30.00", "70.00"),
        )
        data = self.dashboard()
        self.assertEqual((data["expenses"], data["income"]), ("72.50", "0.00"))
        self.assertEqual(data["returned_count"], 0)
        self.assertEqual(self.listed(), ["CAFE", "SHOES"])
        # Sorting follows what the purchase now counts.
        self.add(shoes, "69.00")
        self.assertEqual(self.listed(sort="amount_desc"), ["CAFE", "SHOES"])

    def test_a_fully_returned_purchase_is_left_out_and_listed_separately(self):
        self.upload(SHOES + CAFE)
        shoes = self.entry("SHOES")
        self.assertEqual(self.add(shoes, "100").status_code, 201)
        data = self.dashboard()
        self.assertEqual(data["expenses"], "2.50")
        self.assertEqual([(c["amount"], c["count"]) for c in data["categories"]], [("2.50", 1)])
        self.assertEqual(data["returned_count"], 1)
        self.assertEqual(self.listed(), ["CAFE"])
        self.assertEqual(self.listed(returned_only=True), ["SHOES"])
        self.assertEqual(self.dashboard(returned_only=True)["expenses"], "2.50")
        # History still holds every record.
        self.assertEqual(len(self.entries()), 2)

    def test_a_linked_incoming_transaction_stops_counting_as_income(self):
        self.upload(SHOES + REFUND + BIG_REFUND)
        shoes, refund, big = map(self.entry, ("SHOES", "SHOES REFUND", "BIG REFUND"))
        self.assertEqual(self.dashboard()["income"], "180.00")
        saved = self.add(shoes, "30.00", refund)
        self.assertEqual(saved.status_code, 201, saved.text)
        source = saved.json()["returns"][0]["source"]
        self.assertEqual((source["namen"], source["available"]), ("SHOES REFUND", "0.00"))
        data = self.dashboard()
        self.assertEqual((data["expenses"], data["income"]), ("70.00", "150.00"))
        self.assertNotIn("SHOES REFUND", self.listed())
        self.assertEqual(self.entry("SHOES REFUND")["net_amount"], "0.00")
        # Only part of a larger incoming transaction is used; the rest stays income.
        self.assertEqual(self.add(shoes, "70.00", big).status_code, 201)
        data = self.dashboard()
        self.assertEqual((data["expenses"], data["income"]), ("0.00", "80.00"))
        used = self.entry("BIG REFUND")
        self.assertEqual((used["returned_amount"], used["net_amount"]), ("70.00", "80.00"))
        self.assertEqual(self.listed(), ["BIG REFUND"])

    def test_one_incoming_transaction_can_cover_several_purchases_up_to_its_amount(self):
        self.upload(SHOES + CAFE + REFUND)
        shoes, cafe, refund = map(self.entry, ("SHOES", "CAFE", "SHOES REFUND"))
        self.assertEqual(self.add(shoes, "28.00", refund).status_code, 201)
        self.assertEqual(self.add(cafe, "2.50", refund).status_code, 409)
        self.assertEqual(self.add(cafe, "2.00", refund).status_code, 201)
        self.assertEqual(self.dashboard()["income"], "0.00")

    def test_candidates_offer_only_incoming_money_that_is_left_best_match_first(self):
        self.upload(SHOES + CAFE + REFUND + BIG_REFUND)
        shoes = self.entry("SHOES")
        url = f"/api/ledger/transactions/{shoes['id']}/return-candidates"

        def names(**params):
            return [e["namen"] for e in self.client.get(url, params=params).json()["entries"]]

        self.assertEqual(names(), ["SHOES REFUND", "BIG REFUND"])
        self.assertEqual(names(search="big"), ["BIG REFUND"])
        self.add(shoes, "30.00", self.entry("SHOES REFUND"))
        self.assertEqual(names(), ["BIG REFUND"])

    def test_an_incoming_refund_can_be_marked_for_a_purchase_from_its_own_side(self):
        rows = row("01.04.2026", "", "30,00", "SOCKS", "Other shop")
        later = row("25.04.2026", "", "30,00", "LATER", "Other shop")
        self.upload(SHOES + CAFE + rows + later + REFUND)
        refund = self.entry("SHOES REFUND")
        url = f"/api/ledger/transactions/{refund['id']}"

        def targets(**params):
            page = self.client.get(f"{url}/refund-targets", params=params).json()
            return page["entries"]

        # Exact amount first (before the refund, then after), then the same counterparty.
        self.assertEqual([t["namen"] for t in targets()], ["SOCKS", "LATER", "CAFE", "SHOES"])
        self.assertEqual([t["namen"] for t in targets(search="shoe")], ["SHOES"])
        shoes = targets(search="shoe")[0]
        saved = self.add({"id": shoes["transaction_id"]}, "20.00", refund)
        self.assertEqual(saved.status_code, 201, saved.text)
        view = self.client.get(f"{url}/refunds").json()
        self.assertEqual((view["used_amount"], view["available_amount"]), ("20.00", "10.00"))
        link = view["refunds"][0]
        self.assertEqual(
            (link["amount"], link["purchase"]["namen"], link["purchase"]["remaining"]),
            ("20.00", "SHOES", "80.00"),
        )
        self.assertNotIn("SHOES", [t["namen"] for t in targets()])
        self.assertEqual(self.dashboard()["income"], "10.00")
        purchase = {"id": shoes["transaction_id"]}
        removed = self.remove(purchase, link["id"], link["purchase"]["returns_revision"])
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(self.client.get(f"{url}/refunds").json()["refunds"], [])
        self.assertEqual(self.dashboard()["income"], "30.00")
        # Neither a purchase nor a transfer can be offered as a refund.
        cafe = self.entry("CAFE")["id"]
        for path in ("refunds", "refund-targets"):
            response = self.client.get(f"/api/ledger/transactions/{cafe}/{path}")
            self.assertEqual(response.status_code, 422, path)
        self.client.put(
            f"{url}/transfer", json={"is_internal_transfer": True, "expected_revision": 0}
        ).raise_for_status()
        self.assertEqual(targets(), [])

    def test_removing_a_return_restores_the_expense_and_income(self):
        self.upload(SHOES + REFUND)
        shoes, refund = map(self.entry, ("SHOES", "SHOES REFUND"))
        saved = self.add(shoes, "30.00", refund).json()
        removed = self.remove(shoes, saved["returns"][0]["id"], saved["returns_revision"])
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["returns"], [])
        data = self.dashboard()
        self.assertEqual((data["expenses"], data["income"]), ("100.00", "30.00"))

    def test_stale_and_invalid_saves_change_nothing(self):
        self.upload(SHOES + CAFE + REFUND)
        shoes, cafe, refund = map(self.entry, ("SHOES", "CAFE", "SHOES REFUND"))
        self.assertEqual(self.add(shoes, "30.00", revision=0).status_code, 201)
        # A retried request carries the old revision and cannot count the money twice.
        self.assertEqual(self.add(shoes, "30.00", revision=0).status_code, 409)
        self.assertEqual(self.remove(shoes, "missing", 0).status_code, 409)
        self.assertEqual(self.remove(shoes, "missing", 1).status_code, 404)
        for amount in ("0", "-1", "70.01", "1.001", "x"):
            self.assertEqual(self.add(shoes, amount).status_code, 422, amount)
        self.assertEqual(self.add(shoes, "1", cafe).status_code, 422)
        self.assertEqual(self.add(shoes, "1", {"id": "missing"}).status_code, 404)
        self.assertEqual(self.add(shoes, "1", refund).status_code, 201)
        self.assertEqual(self.add(shoes, "1", refund).status_code, 409)
        self.client.put(
            f"/api/ledger/transactions/{cafe['id']}/transfer",
            json={"is_internal_transfer": True, "expected_revision": 0},
        ).raise_for_status()
        self.assertEqual(self.add(cafe, "1").status_code, 422)
        refused = self.client.post(
            f"/api/ledger/transactions/{refund['id']}/returns",
            json={"amount": "1", "expected_revision": 0},
        )
        self.assertEqual(refused.status_code, 422)
        view = self.view(shoes)
        self.assertEqual((view["returned_amount"], view["returns_revision"]), ("31.00", 2))
        self.assertEqual(self.view(cafe)["returns_revision"], 0)

    def test_deleting_either_side_removes_the_return(self):
        self.upload(SHOES + REFUND + BIG_REFUND)
        shoes, refund, big = map(self.entry, ("SHOES", "SHOES REFUND", "BIG REFUND"))
        self.add(shoes, "30.00", refund)
        self.add(shoes, "5.00", big)
        url = "/api/ledger/transactions/"
        self.assertEqual(self.client.delete(url + refund["id"]).status_code, 204)
        view = self.view(shoes)
        self.assertEqual((view["returned_amount"], view["returns_revision"]), ("5.00", 3))
        self.assertEqual(self.client.delete(url + shoes["id"]).status_code, 204)
        self.assertEqual(self.entry("BIG REFUND")["net_amount"], "150.00")
        with closing(self.store.ledger.connect()) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_upgrade_keeps_existing_data_and_the_backup_restores(self):
        old_path = self.path.parent / "old.sqlite3"
        backup = self.path.parent / "backup.sqlite3"
        with patch.dict(MIGRATIONS, ledger=MIGRATIONS["ledger"][:6]):
            old = TagStore(old_path)
            LedgerService(old, self.provider).upload((HEADER + SHOES).encode(), classify=False)
        with closing(old.ledger.connect()) as db, closing(sqlite3.connect(backup)) as copy:
            before = [dict(r) for r in db.execute("SELECT * FROM transactions")]
            db.backup(copy)
        for path in (old_path, backup):
            upgraded = TagStore(path)
            with closing(upgraded.ledger.connect()) as db:
                rows = [dict(r) for r in db.execute("SELECT * FROM transactions")]
                for upgraded_row in rows:
                    self.assertEqual(upgraded_row.pop("returns_revision"), 0)
                self.assertEqual(rows, before)
                count = db.execute("SELECT COUNT(*) FROM transaction_returns").fetchone()[0]
                self.assertEqual(count, 0)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
