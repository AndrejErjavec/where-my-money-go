from __future__ import annotations

import sqlite3
from contextlib import closing
from uuid import uuid4

from app.ledger import LedgerStore
from app.ledger_models import LedgerNotFound, TransferChange, TransferConflict


class TransferStore:
    """Durable, taxonomy-independent transfer decisions and revision-safe Undo."""

    def __init__(self, ledger: LedgerStore):
        self.ledger = ledger

    def _write(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        row: sqlite3.Row,
        value: bool,
        undo_of: str | None = None,
    ) -> TransferChange:
        batch_id = uuid4().hex
        revision = row["transfer_revision"] + 1
        db.execute(
            """UPDATE transactions SET is_internal_transfer=?,transfer_revision=?
            WHERE owner_id=? AND id=?""",
            (int(value), revision, owner_id, row["id"]),
        )
        db.execute(
            """INSERT INTO transfer_changes
            (batch_id,owner_id,account_id,transaction_id,previous_value,new_value,revision,undo_of)
            VALUES (?,?,?,?,?,?,?,?)""",
            (
                batch_id,
                owner_id,
                row["account_id"],
                row["id"],
                row["is_internal_transfer"],
                int(value),
                revision,
                undo_of,
            ),
        )
        return TransferChange(batch_id, row["id"], value, revision)

    def set_transfer(
        self, owner_id: str, transaction_id: str, value: bool, expected_revision: int
    ) -> TransferChange:
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self.set_transfer_in(db, owner_id, transaction_id, value, expected_revision)

    def set_transfer_in(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        transaction_id: str,
        value: bool,
        expected_revision: int,
    ) -> TransferChange:
        """Set the marker inside a caller-owned write transaction."""
        row = db.execute(
            "SELECT * FROM transactions WHERE owner_id=? AND id=? AND deleted_at IS NULL",
            (owner_id, transaction_id),
        ).fetchone()
        if row is None:
            raise LedgerNotFound("Transaction not found.")
        if row["transfer_revision"] != expected_revision:
            raise TransferConflict("Transfer status changed; refresh before saving again.")
        if bool(row["is_internal_transfer"]) == value:
            return TransferChange(None, transaction_id, value, expected_revision)
        return self._write(db, owner_id, row, value)

    def undo(self, owner_id: str, batch_id: str) -> TransferChange:
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            change = db.execute(
                "SELECT * FROM transfer_changes WHERE owner_id=? AND batch_id=?",
                (owner_id, batch_id),
            ).fetchone()
            if change is None:
                raise LedgerNotFound("Transfer change not found.")
            row = db.execute(
                "SELECT * FROM transactions WHERE owner_id=? AND id=? AND deleted_at IS NULL",
                (owner_id, change["transaction_id"]),
            ).fetchone()
            if row is None:
                raise LedgerNotFound("Transaction not found.")
            if row["transfer_revision"] != change["revision"]:
                raise TransferConflict("A newer transfer decision prevents Undo.")
            return self._write(db, owner_id, row, bool(change["previous_value"]), batch_id)
