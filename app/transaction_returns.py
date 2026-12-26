from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from uuid import uuid4

from app.ledger import LedgerStore
from app.ledger_models import (
    LedgerNotFound,
    RefundLink,
    RefundsView,
    RefundTarget,
    RefundTargetPage,
    ReturnCandidatePage,
    ReturnConflict,
    ReturnEntry,
    ReturnSource,
    ReturnsView,
    decimal_amount,
)

_AMOUNT = re.compile(r"[0-9]{1,13}(\.[0-9]{1,2})?")

# A linked incoming transaction may cover several purchases, up to its own amount.
_SOURCES = """SELECT t.id,t.account_id,t.transaction_date,t.namen,t.display_name,t.counterparty,
    t.amount_minor,t.direction,t.currency,t.is_internal_transfer,
    COALESCE((SELECT SUM(r.amount_minor) FROM transaction_returns r
        WHERE r.owner_id=t.owner_id AND r.return_transaction_id=t.id),0) AS used_minor
    FROM transactions t WHERE t.owner_id=? AND t.deleted_at IS NULL"""

_PURCHASES = """SELECT t.*,
    COALESCE((SELECT SUM(r.amount_minor) FROM transaction_returns r
        WHERE r.owner_id=t.owner_id AND r.transaction_id=t.id),0) AS returned_minor
    FROM transactions t WHERE t.owner_id=? AND t.deleted_at IS NULL"""

_SEARCH = (
    " AND (instr(casefold(namen),?)>0 OR instr(casefold(counterparty),?)>0"
    " OR instr(casefold(display_name),?)>0)"
)


def _search(db: sqlite3.Connection, search: str, limit: int, offset: int) -> tuple[str, list[str]]:
    """Validate a match list request and return its optional search clause and parameters."""
    if not 1 <= limit <= 100 or not 0 <= offset <= 1_000_000:
        raise ValueError("Invalid pagination bounds.")
    if len(search) > 200:
        raise ValueError("Search may not exceed 200 characters.")
    if not search.strip():
        return "", []
    db.create_function("casefold", 1, lambda value: (value or "").casefold())
    return _SEARCH, [search.strip().casefold()] * 3


def _target(row: sqlite3.Row) -> RefundTarget:
    return RefundTarget(
        row["id"],
        row["transaction_date"],
        row["namen"],
        row["display_name"],
        row["counterparty"],
        decimal_amount(row["amount_minor"]),
        decimal_amount(max(abs(row["amount_minor"]) - row["returned_minor"], 0)),
        row["returns_revision"],
    )


def _source(row: sqlite3.Row) -> ReturnSource:
    return ReturnSource(
        row["id"],
        row["transaction_date"],
        row["namen"],
        row["display_name"],
        row["counterparty"],
        decimal_amount(row["amount_minor"]),
        decimal_amount(max(abs(row["amount_minor"]) - row["used_minor"], 0)),
    )


class ReturnStore:
    """Returns recorded against purchases. Original amounts and directions never change."""

    def __init__(self, ledger: LedgerStore):
        self.ledger = ledger

    def _purchase(self, db: sqlite3.Connection, owner_id: str, transaction_id: str) -> sqlite3.Row:
        row: sqlite3.Row | None = db.execute(
            "SELECT * FROM transactions WHERE owner_id=? AND id=? AND deleted_at IS NULL",
            (owner_id, transaction_id),
        ).fetchone()
        if row is None:
            raise LedgerNotFound("Transaction not found.")
        return row

    def _returned(self, db: sqlite3.Connection, owner_id: str, transaction_id: str) -> int:
        row = db.execute(
            """SELECT COALESCE(SUM(amount_minor),0) FROM transaction_returns
            WHERE owner_id=? AND transaction_id=?""",
            (owner_id, transaction_id),
        ).fetchone()
        return int(row[0])

    def _view(self, db: sqlite3.Connection, owner_id: str, transaction_id: str) -> ReturnsView:
        purchase = self._purchase(db, owner_id, transaction_id)
        sources = {
            row["id"]: _source(row)
            for row in db.execute(
                f"""SELECT * FROM ({_SOURCES}) WHERE id IN (SELECT return_transaction_id
                FROM transaction_returns WHERE owner_id=? AND transaction_id=?)""",
                (owner_id, owner_id, transaction_id),
            )
        }
        entries = tuple(
            ReturnEntry(
                row["id"],
                decimal_amount(row["amount_minor"]),
                sources.get(row["return_transaction_id"]),
            )
            for row in db.execute(
                """SELECT * FROM transaction_returns WHERE owner_id=? AND transaction_id=?
                ORDER BY created_at,id""",
                (owner_id, transaction_id),
            )
        )
        returned = self._returned(db, owner_id, transaction_id)
        return ReturnsView(
            transaction_id,
            decimal_amount(purchase["amount_minor"]),
            decimal_amount(returned),
            decimal_amount(max(abs(purchase["amount_minor"]) - returned, 0)),
            purchase["returns_revision"],
            entries,
        )

    def view(self, owner_id: str, transaction_id: str) -> ReturnsView:
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            return self._view(db, owner_id, transaction_id)

    def candidates(
        self,
        owner_id: str,
        transaction_id: str,
        *,
        search: str = "",
        limit: int = 10,
        offset: int = 0,
    ) -> ReturnCandidatePage:
        """Incoming transactions that still have money to give to this purchase."""
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            matching, terms = _search(db, search, limit, offset)
            purchase = self._purchase(db, owner_id, transaction_id)
            query = f"""SELECT * FROM ({_SOURCES}) WHERE direction='income' AND currency=?
                AND is_internal_transfer=0 AND abs(amount_minor)>used_minor
                AND id NOT IN (SELECT return_transaction_id FROM transaction_returns
                    WHERE owner_id=? AND transaction_id=? AND return_transaction_id IS NOT NULL)"""
            params: list[str | int] = [owner_id, purchase["currency"], owner_id, transaction_id]
            query += matching
            params.extend(terms)
            total = db.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
            remaining = abs(purchase["amount_minor"]) - self._returned(db, owner_id, transaction_id)
            date = purchase["transaction_date"]
            # Likely matches first: the exact open amount, then money that arrived after the
            # purchase, soonest first.
            rows = db.execute(
                f"""{query} ORDER BY (abs(amount_minor)-used_minor=?) DESC,
                COALESCE(transaction_date>=?,0) DESC,
                CASE WHEN transaction_date>=? THEN transaction_date END ASC,
                transaction_date DESC,id LIMIT ? OFFSET ?""",
                (*params, remaining, date, date, limit, offset),
            ).fetchall()
            return ReturnCandidatePage(tuple(map(_source, rows)), total, limit, offset)

    def _incoming(self, db: sqlite3.Connection, owner_id: str, transaction_id: str) -> sqlite3.Row:
        row: sqlite3.Row | None = db.execute(
            f"SELECT * FROM ({_SOURCES}) WHERE id=?", (owner_id, transaction_id)
        ).fetchone()
        if row is None:
            raise LedgerNotFound("Transaction not found.")
        if row["direction"] != "income":
            raise ValueError("Only incoming money can be a refund.")
        return row

    def refunds(self, owner_id: str, transaction_id: str) -> RefundsView:
        """The purchases an incoming transaction refunds: the same records, seen from its side."""
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            incoming = self._incoming(db, owner_id, transaction_id)
            purchases = {
                row["id"]: _target(row)
                for row in db.execute(
                    f"""SELECT * FROM ({_PURCHASES}) WHERE id IN (SELECT transaction_id
                    FROM transaction_returns WHERE owner_id=? AND return_transaction_id=?)""",
                    (owner_id, owner_id, transaction_id),
                )
            }
            links = tuple(
                RefundLink(
                    row["id"],
                    decimal_amount(row["amount_minor"]),
                    purchases[row["transaction_id"]],
                )
                for row in db.execute(
                    """SELECT * FROM transaction_returns
                    WHERE owner_id=? AND return_transaction_id=? ORDER BY created_at,id""",
                    (owner_id, transaction_id),
                )
            )
            return RefundsView(
                transaction_id,
                decimal_amount(incoming["amount_minor"]),
                decimal_amount(incoming["used_minor"]),
                decimal_amount(max(abs(incoming["amount_minor"]) - incoming["used_minor"], 0)),
                links,
            )

    def refund_targets(
        self,
        owner_id: str,
        transaction_id: str,
        *,
        search: str = "",
        limit: int = 10,
        offset: int = 0,
    ) -> RefundTargetPage:
        """Purchases this incoming transaction can still be a refund for."""
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            matching, terms = _search(db, search, limit, offset)
            incoming = self._incoming(db, owner_id, transaction_id)
            available = abs(incoming["amount_minor"]) - incoming["used_minor"]
            if incoming["is_internal_transfer"] or available <= 0:
                return RefundTargetPage((), 0, limit, offset)
            query = f"""SELECT * FROM ({_PURCHASES}) WHERE direction='expense' AND currency=?
                AND is_internal_transfer=0 AND abs(amount_minor)>returned_minor
                AND id NOT IN (SELECT transaction_id FROM transaction_returns
                    WHERE owner_id=? AND return_transaction_id=?){matching}"""
            params: list[str | int] = [
                owner_id,
                incoming["currency"],
                owner_id,
                transaction_id,
                *terms,
            ]
            total = db.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
            date = incoming["transaction_date"]
            # Likely matches first: the exact open amount, then the same counterparty, then the
            # latest purchase made before the money came back.
            rows = db.execute(
                f"""{query} ORDER BY (abs(amount_minor)-returned_minor=?) DESC,
                COALESCE(lower(counterparty)=lower(?),0) DESC,
                COALESCE(transaction_date<=?,0) DESC,
                CASE WHEN transaction_date<=? THEN transaction_date END DESC,
                transaction_date,id LIMIT ? OFFSET ?""",
                (*params, available, incoming["counterparty"], date, date, limit, offset),
            ).fetchall()
            return RefundTargetPage(tuple(map(_target, rows)), total, limit, offset)

    def _bump(
        self, db: sqlite3.Connection, owner_id: str, purchase: sqlite3.Row, expected: int
    ) -> None:
        if purchase["returns_revision"] != expected:
            raise ReturnConflict("Returns changed; refresh before saving again.")
        db.execute(
            "UPDATE transactions SET returns_revision=? WHERE owner_id=? AND id=?",
            (expected + 1, owner_id, purchase["id"]),
        )

    def add(
        self,
        owner_id: str,
        transaction_id: str,
        amount: str,
        return_transaction_id: str | None,
        expected_revision: int,
    ) -> ReturnsView:
        if not _AMOUNT.fullmatch(amount) or not Decimal(amount):
            raise ValueError("Enter an amount above zero with at most two decimal places.")
        amount_minor = int(Decimal(amount) * 100)
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            purchase = self._purchase(db, owner_id, transaction_id)
            self._bump(db, owner_id, purchase, expected_revision)
            if purchase["direction"] != "expense":
                raise ValueError("Only an expense can have a return.")
            if purchase["is_internal_transfer"]:
                raise ValueError("A transfer between your own accounts cannot have a return.")
            remaining = abs(purchase["amount_minor"]) - self._returned(db, owner_id, transaction_id)
            if amount_minor > remaining:
                raise ValueError("Returns cannot add up to more than the purchase amount.")
            return_account_id = None
            if return_transaction_id is not None:
                source = db.execute(
                    f"SELECT * FROM ({_SOURCES}) WHERE id=?", (owner_id, return_transaction_id)
                ).fetchone()
                if source is None:
                    raise LedgerNotFound("Incoming transaction not found.")
                if source["direction"] != "income" or source["is_internal_transfer"]:
                    raise ValueError("Link an incoming transaction that is not a transfer.")
                if source["currency"] != purchase["currency"]:
                    raise ValueError("A return must use the currency of the purchase.")
                if db.execute(
                    """SELECT 1 FROM transaction_returns
                    WHERE owner_id=? AND transaction_id=? AND return_transaction_id=?""",
                    (owner_id, transaction_id, return_transaction_id),
                ).fetchone():
                    raise ReturnConflict("That transaction is already linked; remove it first.")
                if amount_minor > abs(source["amount_minor"]) - source["used_minor"]:
                    raise ReturnConflict("That incoming transaction does not have this much left.")
                return_account_id = source["account_id"]
            db.execute(
                """INSERT INTO transaction_returns (id,owner_id,account_id,transaction_id,
                return_account_id,return_transaction_id,amount_minor) VALUES (?,?,?,?,?,?,?)""",
                (
                    uuid4().hex,
                    owner_id,
                    purchase["account_id"],
                    transaction_id,
                    return_account_id,
                    return_transaction_id,
                    amount_minor,
                ),
            )
            return self._view(db, owner_id, transaction_id)

    def remove(
        self, owner_id: str, transaction_id: str, return_id: str, expected_revision: int
    ) -> ReturnsView:
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            purchase = self._purchase(db, owner_id, transaction_id)
            self._bump(db, owner_id, purchase, expected_revision)
            removed = db.execute(
                "DELETE FROM transaction_returns WHERE owner_id=? AND transaction_id=? AND id=?",
                (owner_id, transaction_id, return_id),
            )
            if not removed.rowcount:
                raise LedgerNotFound("Return not found.")
            return self._view(db, owner_id, transaction_id)
