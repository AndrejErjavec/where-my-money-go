from __future__ import annotations

import sqlite3
import unicodedata
from contextlib import closing

from app.ledger import LedgerStore
from app.ledger_models import LedgerNotFound, TransactionNameChange, TransactionNameConflict


class TransactionNames:
    """Owner-scoped display names, independent of financial and matching fields."""

    def __init__(self, ledger: LedgerStore):
        self.ledger = ledger

    def rename(
        self, owner_id: str, transaction_id: str, name: str | None, expected_revision: int
    ) -> TransactionNameChange:
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self.rename_in(db, owner_id, transaction_id, name, expected_revision)

    def rename_in(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        transaction_id: str,
        name: str | None,
        expected_revision: int,
    ) -> TransactionNameChange:
        """Rename inside a caller-owned write transaction."""
        if name is not None:
            name = name.strip()
            if not 1 <= len(name) <= 200 or any(
                unicodedata.category(char) in {"Cc", "Zl", "Zp"} for char in name
            ):
                raise ValueError("Use a transaction name of 1–200 characters on one line.")
        if type(expected_revision) is not int or not 0 <= expected_revision < 9_007_199_254_740_991:
            raise ValueError("Invalid name revision.")
        row = db.execute(
            "SELECT display_name,name_revision FROM transactions WHERE owner_id=? AND id=? "
            "AND deleted_at IS NULL",
            (owner_id, transaction_id),
        ).fetchone()
        if row is None:
            raise LedgerNotFound("Transaction not found.")
        if row["name_revision"] != expected_revision:
            raise TransactionNameConflict(
                "Transaction name changed; reload the current name before saving again."
            )
        revision = expected_revision
        if row["display_name"] != name:
            revision += 1
            db.execute(
                """UPDATE transactions SET display_name=?,name_revision=?
                WHERE owner_id=? AND id=?""",
                (name, revision, owner_id, transaction_id),
            )
        return TransactionNameChange(transaction_id, name, revision)
