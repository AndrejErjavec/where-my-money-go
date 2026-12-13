from __future__ import annotations

import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from app.cache import description_key
from app.import_rules import FINGERPRINT_VERSION, NORMALIZATION_VERSION
from app.import_service import transaction_fingerprint
from app.ledger import LOCAL_OWNER_ID
from app.ledger_models import LedgerNotFound, ManualTransactionConflict
from app.ledger_review import LedgerReview, ReviewEdit
from app.review import group_id
from app.taxonomy import TaxonomySnapshot

_AMOUNT = re.compile(r"[0-9]{1,13}(\.[0-9]{1,2})?")


@dataclass(frozen=True)
class ManualEntry:
    """Client-supplied values. The ID makes a retried request write only once."""

    id: str
    account_id: str
    transaction_date: date
    direction: Literal["income", "expense"]
    amount: str
    namen: str
    counterparty: str | None = None
    category_id: str | None = None
    is_internal_transfer: bool = False
    context_revision: str | None = None


@dataclass(frozen=True)
class ContextPreview:
    count: int
    category: str | None
    revision: str | None


def _line(value: str, limit: int, label: str) -> str:
    value = value.strip()
    if len(value) > limit or any(unicodedata.category(c) in {"Cc", "Zl", "Zp"} for c in value):
        raise ValueError(f"Use a {label} of at most {limit} characters on one line.")
    return value


class ManualTransactions:
    """Hand-entered transactions of the local owner. No provider work."""

    def __init__(self, review: LedgerReview):
        self.review = review
        self.store = review.store

    def _group(
        self, db: sqlite3.Connection, snapshot: TaxonomySnapshot, identity: str
    ) -> sqlite3.Row | None:
        query, params = self.review._group_query(db, snapshot)
        row: sqlite3.Row | None = db.execute(
            f"SELECT * FROM ({query}) WHERE id=?", (*params, identity)
        ).fetchone()
        return row

    def preview(
        self,
        snapshot: TaxonomySnapshot,
        namen: str,
        direction: Literal["income", "expense"],
        counterparty: str | None,
    ) -> ContextPreview:
        """Describe the saved transactions a category choice would also change."""
        namen = _line(namen, 500, "description")
        counterparty = _line(counterparty or "", 200, "counterparty")
        with closing(self.store.ledger.connect()) as db:
            db.execute("BEGIN")
            row = self._group(db, snapshot, group_id(namen, direction, counterparty))
            if row is None:
                return ContextPreview(0, None, None)
            group = self.review._group(row, snapshot.id)
            return ContextPreview(group.count, group.category, group.revision)

    def create(self, snapshot: TaxonomySnapshot, entry: ManualEntry) -> bool:
        """Save the entry and any category decision atomically; False for a retry."""
        namen = _line(entry.namen, 500, "description")
        if not namen:
            raise ValueError("Enter a description.")
        counterparty = _line(entry.counterparty or "", 200, "counterparty") or None
        if not _AMOUNT.fullmatch(entry.amount) or not Decimal(entry.amount):
            raise ValueError("Enter an amount above zero with at most two decimal places.")
        amount_minor = int(Decimal(entry.amount) * 100)
        category = None
        if entry.category_id is not None:
            category = next(
                (c.definition.name for c in snapshot.categories if c.id == entry.category_id), None
            )
            if category is None:
                raise LedgerNotFound("Category not found in this taxonomy.")
        namen_key = description_key(namen)
        counterparty_key = description_key(counterparty or "")
        identity = group_id(namen, entry.direction, counterparty or "")
        stored = (
            entry.account_id,
            entry.transaction_date.isoformat(),
            entry.direction,
            amount_minor,
            namen,
            counterparty,
        )
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM transactions WHERE id=?", (entry.id,)).fetchone()
            if existing is not None:
                self._check_retry(db, snapshot, existing, entry, stored)
                return False
            if not db.execute(
                "SELECT 1 FROM accounts WHERE owner_id=? AND id=?",
                (LOCAL_OWNER_ID, entry.account_id),
            ).fetchone():
                raise LedgerNotFound("Account not found.")
            if category is not None:
                row = self._group(db, snapshot, identity)
                current = self.review._group(row, snapshot.id).revision if row else None
                if current != entry.context_revision:
                    raise ManualTransactionConflict(
                        "Matching transactions changed; review the category and save again."
                    )
            db.execute(
                """INSERT INTO transactions
                (id,owner_id,account_id,transaction_date,direction,amount_minor,currency,
                 namen,description_key,counterparty,counterparty_key,normalization_version,
                 fingerprint,fingerprint_version,original_amount,is_internal_transfer,source)
                VALUES (?,?,?,?,?,?,'EUR',?,?,?,?,?,?,?,?,?,'manual')""",
                (
                    entry.id,
                    LOCAL_OWNER_ID,
                    entry.account_id,
                    entry.transaction_date.isoformat(),
                    entry.direction,
                    amount_minor,
                    namen,
                    namen_key,
                    counterparty,
                    counterparty_key,
                    NORMALIZATION_VERSION,
                    transaction_fingerprint(
                        entry.transaction_date,
                        entry.direction,
                        amount_minor,
                        "EUR",
                        namen_key,
                        counterparty_key,
                    ),
                    FINGERPRINT_VERSION,
                    entry.amount,
                    int(entry.is_internal_transfer),
                ),
            )
            self.store.resolve_in_transaction(
                db, LOCAL_OWNER_ID, snapshot.id, [entry.id], self.review.classifier
            )
            if category is not None:
                row = self._group(db, snapshot, identity)
                assert row is not None  # the entry inserted above belongs to this group
                self.review.save_in(
                    db,
                    snapshot,
                    [
                        ReviewEdit(
                            identity,
                            self.review._group(row, snapshot.id).revision,
                            category=category,
                        )
                    ],
                )
        return True

    def _check_retry(
        self,
        db: sqlite3.Connection,
        snapshot: TaxonomySnapshot,
        existing: sqlite3.Row,
        entry: ManualEntry,
        stored: tuple[object, ...],
    ) -> None:
        tag = db.execute(
            "SELECT category_id FROM transaction_tags WHERE owner_id=? AND taxonomy_id=? AND transaction_id=?",
            (LOCAL_OWNER_ID, snapshot.taxonomy_id, entry.id),
        ).fetchone()
        columns = (
            "account_id",
            "transaction_date",
            "direction",
            "amount_minor",
            "namen",
            "counterparty",
        )
        if (
            existing["owner_id"] != LOCAL_OWNER_ID
            or existing["source"] != "manual"
            or existing["deleted_at"] is not None
            or tuple(existing[column] for column in columns) != stored
            or bool(existing["is_internal_transfer"]) != entry.is_internal_transfer
            or (entry.category_id is not None and (tag is None or tag[0] != entry.category_id))
        ):
            raise ManualTransactionConflict(
                "This entry was already saved with other values. Check History before adding it again."
            )

    def delete(self, transaction_id: str) -> None:
        """Hide a manual entry. Repeating the request is harmless."""
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT source FROM transactions WHERE owner_id=? AND id=?",
                (LOCAL_OWNER_ID, transaction_id),
            ).fetchone()
            if row is None:
                raise LedgerNotFound("Transaction not found.")
            if row["source"] != "manual":
                raise ManualTransactionConflict("Only manually added transactions can be deleted.")
            db.execute(
                """UPDATE transactions SET deleted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE owner_id=? AND id=? AND deleted_at IS NULL""",
                (LOCAL_OWNER_ID, transaction_id),
            )
