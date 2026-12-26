from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.tag_resolution import TagSource

TransactionSource = Literal["imported", "manual"]
TransactionSort = Literal["date_desc", "date_asc", "amount_desc", "amount_asc"]
ReviewSort = Literal["group_size", "date_desc", "date_asc", "amount_desc", "amount_asc"]


def decimal_amount(minor: int) -> str:
    return f"{'-' if minor < 0 else ''}{abs(minor) // 100}.{abs(minor) % 100:02d}"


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
    # Money that came back (expense) or was used as a return (income), and what still counts.
    # net_amount keeps the sign of amount, which is never changed.
    returned_amount: str = "0.00"
    net_amount: str = "0.00"
    returns_revision: int = 0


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
    returned_count: int = 0


@dataclass(frozen=True)
class InsightMonth:
    month: str
    income: str
    expenses: str
    net: str
    # Unfinished or only partly imported; left out of averages and comparisons.
    partial: bool
    has_data: bool


@dataclass(frozen=True)
class InsightSummary:
    months: int
    average_expenses: str
    net: str
    savings_rate: str | None


@dataclass(frozen=True)
class InsightCategory:
    category_id: str | None
    category_name: str
    total: str
    # One entry per month of InsightsView.months, in the same order.
    amounts: tuple[str, ...]


@dataclass(frozen=True)
class InsightChangeCategory:
    category_id: str | None
    category_name: str
    current: str
    average: str
    difference: str


@dataclass(frozen=True)
class InsightChange:
    month: str
    partial: bool
    baseline_months: tuple[str, ...]
    options: tuple[str, ...]
    current: str
    average: str
    difference: str
    categories: tuple[InsightChangeCategory, ...]


@dataclass(frozen=True)
class InsightMerchant:
    name: str
    amount: str
    count: int
    average: str


@dataclass(frozen=True)
class InsightsView:
    currency: Literal["EUR"]
    data_from: str | None
    data_to: str | None
    undated_count: int
    months: tuple[InsightMonth, ...]
    current: InsightSummary | None
    previous: InsightSummary | None
    categories: tuple[InsightCategory, ...]
    change: InsightChange | None
    untagged: str
    untagged_share: str | None
    merchants: tuple[InsightMerchant, ...]
    unattributed_amount: str
    unattributed_count: int
    largest: tuple[TransactionView, ...]


@dataclass(frozen=True)
class ReturnSource:
    """An incoming transaction and how much of it is not yet used as a return."""

    transaction_id: str
    transaction_date: str | None
    namen: str
    display_name: str | None
    counterparty: str | None
    amount: str
    available: str


@dataclass(frozen=True)
class ReturnEntry:
    id: str
    amount: str
    source: ReturnSource | None


@dataclass(frozen=True)
class ReturnsView:
    transaction_id: str
    amount: str
    returned_amount: str
    remaining_amount: str
    returns_revision: int
    returns: tuple[ReturnEntry, ...]


@dataclass(frozen=True)
class ReturnCandidatePage:
    entries: tuple[ReturnSource, ...]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class RefundTarget:
    """A purchase as seen from the incoming side. Saving a refund needs its returns_revision."""

    transaction_id: str
    transaction_date: str | None
    namen: str
    display_name: str | None
    counterparty: str | None
    amount: str
    remaining: str
    returns_revision: int


@dataclass(frozen=True)
class RefundLink:
    id: str
    amount: str
    purchase: RefundTarget


@dataclass(frozen=True)
class RefundsView:
    transaction_id: str
    amount: str
    used_amount: str
    available_amount: str
    refunds: tuple[RefundLink, ...]


@dataclass(frozen=True)
class RefundTargetPage:
    entries: tuple[RefundTarget, ...]
    total: int
    limit: int
    offset: int


class ReturnConflict(ValueError):
    """A return decision changed since the client read it."""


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
