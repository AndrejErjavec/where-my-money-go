from __future__ import annotations

from contextlib import closing
from typing import TYPE_CHECKING

from app.ledger_models import LedgerNotFound

if TYPE_CHECKING:
    from app.ledger import LedgerStore


def delete_transaction(ledger: LedgerStore, owner_id: str, transaction_id: str) -> None:
    """Permanently remove a transaction and everything stored about it, atomically.

    Reusable category memory (confirmed rules, legacy mappings, the AI suggestion cache) is keyed by
    description or context rather than by transaction, so it is deliberately left alone. Returns that
    involve it are removed too. Review and transfer history of this transaction is removed with it: an Undo of a batch that also touched
    other transactions then simply skips this one, and a newer decision elsewhere still blocks Undo.

    An imported transaction leaves a data-free tombstone (its import fingerprint only), so a later
    overlapping CSV export does not recreate it. Manual entries are never matched by imports.
    """
    with closing(ledger.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT account_id,source,fingerprint,fingerprint_version
            FROM transactions WHERE owner_id=? AND id=?""",
            (owner_id, transaction_id),
        ).fetchone()
        if row is None:
            raise LedgerNotFound("Transaction not found.")
        key = (owner_id, transaction_id)
        # Returns that used this transaction disappear with it, so those purchases count more again.
        db.execute(
            """UPDATE transactions SET returns_revision=returns_revision+1 WHERE owner_id=? AND id IN
            (SELECT transaction_id FROM transaction_returns
             WHERE owner_id=? AND return_transaction_id=?)""",
            (owner_id, *key),
        )
        db.execute(
            """DELETE FROM transaction_returns
            WHERE owner_id=? AND (transaction_id=? OR return_transaction_id=?)""",
            (*key, transaction_id),
        )
        # Children first: foreign keys are enforced and none of them cascade. Review changes point
        # at transfer changes, and an Undo transfer change points at the change it reverses.
        db.execute("DELETE FROM ledger_review_changes WHERE owner_id=? AND transaction_id=?", key)
        db.execute("DELETE FROM transaction_tags WHERE owner_id=? AND transaction_id=?", key)
        db.execute("DELETE FROM transaction_overrides WHERE owner_id=? AND transaction_id=?", key)
        db.execute(
            "DELETE FROM transfer_changes WHERE owner_id=? AND transaction_id=? AND undo_of IS NOT NULL",
            key,
        )
        db.execute("DELETE FROM transfer_changes WHERE owner_id=? AND transaction_id=?", key)
        db.execute(
            "DELETE FROM import_rows WHERE owner_id=? AND account_id=? AND transaction_id=?",
            (owner_id, row["account_id"], transaction_id),
        )
        if row["source"] == "imported":
            db.execute(
                """INSERT INTO deleted_transactions
                (owner_id,account_id,fingerprint_version,fingerprint) VALUES (?,?,?,?)""",
                (owner_id, row["account_id"], row["fingerprint_version"], row["fingerprint"]),
            )
        db.execute("DELETE FROM transactions WHERE owner_id=? AND id=?", key)
