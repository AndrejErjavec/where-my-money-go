"""One atomic save of a transaction's name, category and transfer marker."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass

from app.ledger import LOCAL_OWNER_ID
from app.ledger_models import LedgerNotFound
from app.ledger_review import LedgerReview, ReviewEdit
from app.review import group_id
from app.taxonomy import TaxonomySnapshot
from app.transaction_names import TransactionNames
from app.transfer_store import TransferStore


@dataclass(frozen=True)
class NameEdit:
    display_name: str | None
    expected_revision: int


@dataclass(frozen=True)
class CategoryEdit:
    """Applies to the whole exact group, so it carries the previewed group revision."""

    category: str
    group_revision: str


@dataclass(frozen=True)
class TransferEdit:
    is_internal_transfer: bool
    expected_revision: int


def edit_transaction(
    review: LedgerReview,
    snapshot: TaxonomySnapshot,
    transaction_id: str,
    *,
    name: NameEdit | None = None,
    category: CategoryEdit | None = None,
    transfer: TransferEdit | None = None,
) -> None:
    """Save every given change, or none of them when any is stale or invalid."""
    if name is None and category is None and transfer is None:
        raise ValueError("Change at least one detail before saving.")
    ledger = review.store.ledger
    with closing(ledger.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT namen,direction,counterparty FROM transactions "
            "WHERE owner_id=? AND id=? AND deleted_at IS NULL",
            (LOCAL_OWNER_ID, transaction_id),
        ).fetchone()
        if row is None:
            raise LedgerNotFound("Transaction not found.")
        # The group revision covers members' transfer markers, so check it before writing them.
        if category is not None:
            identity = group_id(row["namen"], row["direction"], row["counterparty"] or "")
            review.save_in(
                db,
                snapshot,
                [ReviewEdit(identity, category.group_revision, category=category.category)],
            )
        if transfer is not None:
            TransferStore(ledger).set_transfer_in(
                db,
                LOCAL_OWNER_ID,
                transaction_id,
                transfer.is_internal_transfer,
                transfer.expected_revision,
            )
        if name is not None:
            TransactionNames(ledger).rename_in(
                db, LOCAL_OWNER_ID, transaction_id, name.display_name, name.expected_revision
            )
