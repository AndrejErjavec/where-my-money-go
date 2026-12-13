from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.tag_resolution import TagSource

TransactionSource = Literal["imported", "manual"]
TransactionSort = Literal["date_desc", "date_asc", "amount_desc", "amount_asc"]
ReviewSort = Literal["group_size", "date_desc", "date_asc", "amount_desc", "amount_asc"]


class LedgerNotFound(ValueError):
    """A requested record is absent from the trusted owner scope."""


@dataclass(frozen=True)
class AccountView:
    id: str
    name: str
    currency: str
    account_number: str | None


@dataclass(frozen=True)
class ImportStatus:
    id: str
    account_id: str
    status: Literal["completed", "needs_review"]
    row_count: int
    created_at: str
    taxonomy_id: str
    taxonomy_version_id: str
    taxonomy_revision: int
    covered_count: int
    pending_count: int
    unknown_count: int
    reviewed_count: int

    @property
    def classification_status(self) -> Literal["completed", "partial", "pending"]:
        return (
            "completed"
            if self.pending_count == 0
            else "partial"
            if self.covered_count
            else "pending"
        )


@dataclass(frozen=True)
class TransactionTagView:
    category_id: str
    category_name: str
    source: TagSource
    reviewed: bool
    revision: int


@dataclass(frozen=True)
class TransactionView:
    id: str
    account_id: str
    account_number: str | None
    transaction_date: str | None
    booking_date: str | None
    direction: Literal["income", "expense"]
    amount: str
    currency: str
    namen: str
    counterparty: str | None
    tag: TransactionTagView | None
    tag_stale: bool
    is_internal_transfer: bool
    transfer_revision: int
    display_name: str | None = None
    name_revision: int = 0
    source: TransactionSource = "imported"


@dataclass(frozen=True)
class TransactionPage:
    entries: tuple[TransactionView, ...]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class CategoryTotal:
    category_id: str | None
    category_name: str
    direction: Literal["income", "expense"]
    amount: str
    count: int


@dataclass(frozen=True)
class DashboardView:
    transactions: TransactionPage
    income: str
    expenses: str
    currency: Literal["EUR"]
    categories: tuple[CategoryTotal, ...]


class TransferConflict(ValueError):
    """A transfer decision changed since the client read it."""


class ManualTransactionConflict(ValueError):
    """A manual entry cannot be saved or deleted against the current ledger."""


class TransactionNameConflict(ValueError):
    """A transaction name changed since the client read it."""


@dataclass(frozen=True)
class TransactionNameChange:
    transaction_id: str
    display_name: str | None
    name_revision: int


@dataclass(frozen=True)
class TransferChange:
    batch_id: str | None
    transaction_id: str
    is_internal_transfer: bool
    transfer_revision: int


@dataclass(frozen=True)
class ReviewTaggingScope:
    selected_count: int
    pending_count: int
