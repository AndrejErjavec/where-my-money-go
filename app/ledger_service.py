from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from app.categorizer import PROMPT_VERSION, CategorizationError, TokenUsage
from app.classification_service import (
    ClassificationProvider,
    ClassificationResult,
    classify_transactions,
    failure_response,
    log_classification_failure,
)
from app.import_rules import ImportResult
from app.import_service import import_csv
from app.insights import InsightPeriod
from app.ledger import DEFAULT_ACCOUNT_ID, LOCAL_OWNER_ID
from app.ledger_models import (
    DashboardView,
    ImportStatus,
    InsightsView,
    LedgerNotFound,
    RefundsView,
    RefundTargetPage,
    ReturnCandidatePage,
    ReturnsView,
    ReviewSort,
    ReviewTaggingScope,
    TransactionNameChange,
    TransactionPage,
    TransactionSort,
    TransactionSource,
    TransactionView,
    TransferChange,
)
from app.ledger_queries import LedgerQueries
from app.ledger_review import (
    AcceptPreview,
    LedgerReview,
    ReviewCategoryContext,
    ReviewEdit,
    ReviewPage,
    ReviewSaved,
)
from app.manual_transactions import ContextPreview, ManualEntry, ManualTransactions
from app.tag_store import TagStore
from app.taxonomy import ClassifierVersion, TaxonomyConflict, TaxonomySnapshot
from app.taxonomy_editor import (
    CategoryEdit,
    RetagPreview,
    RetagScope,
    TaxonomyEditor,
    TaxonomyEditResult,
    TaxonomyView,
)
from app.transaction_deletion import delete_transaction
from app.transaction_edit import CategoryEdit as TransactionCategoryEdit
from app.transaction_edit import NameEdit, TransferEdit, edit_transaction
from app.transaction_names import TransactionNames
from app.transaction_returns import ReturnStore
from app.transfer_store import TransferStore


@dataclass(frozen=True)
class UploadOutcome:
    imported: ImportResult
    status: ImportStatus | None
    classification: ClassificationResult | None


@dataclass(frozen=True)
class RetryOutcome:
    status: ImportStatus
    classification: ClassificationResult | None


class LedgerService:
    """Request-driven local-ledger operations; no HTTP or SQL in this layer."""

    def __init__(self, store: TagStore, provider: ClassificationProvider | None = None):
        self.store = store
        self.queries = LedgerQueries(store.ledger)
        self.provider = provider
        self.classifier = (
            provider.classifier
            if provider is not None
            else ClassifierVersion(os.environ.get("OPENAI_MODEL") or "gpt-6-luna", PROMPT_VERSION)
        )

    def rename_transaction(
        self, transaction_id: str, name: str | None, expected_revision: int
    ) -> TransactionNameChange:
        return TransactionNames(self.store.ledger).rename(
            LOCAL_OWNER_ID, transaction_id, name, expected_revision
        )

    def edit_transaction(
        self,
        transaction_id: str,
        *,
        taxonomy_version: str | None = None,
        name: NameEdit | None = None,
        category: TransactionCategoryEdit | None = None,
        transfer: TransferEdit | None = None,
    ) -> TransactionView:
        snapshot = self.taxonomy(None)
        if category is not None and snapshot.id != taxonomy_version:
            raise TaxonomyConflict("Taxonomy changed; refresh before saving.")
        edit_transaction(
            self.review(),
            snapshot,
            transaction_id,
            name=name,
            category=category,
            transfer=transfer,
        )
        page = self.history(transaction_ids=[transaction_id], limit=1)
        if not page.entries:
            raise LedgerNotFound("Transaction not found.")
        return page.entries[0]

    def manual_preview(
        self, namen: str, direction: Literal["income", "expense"], counterparty: str | None
    ) -> ContextPreview:
        return ManualTransactions(self.review()).preview(
            self.taxonomy(None), namen, direction, counterparty
        )

    def add_transaction(self, entry: ManualEntry) -> tuple[bool, TransactionView]:
        manual = ManualTransactions(self.review())
        created = manual.create(self.taxonomy(None), entry)
        page = self.history(transaction_ids=[entry.id], limit=1)
        if not page.entries:
            raise LedgerNotFound("Transaction not found.")
        return created, page.entries[0]

    def delete_transaction(self, transaction_id: str) -> None:
        delete_transaction(self.store.ledger, LOCAL_OWNER_ID, transaction_id)

    def taxonomy(self, taxonomy_id: str | None) -> TaxonomySnapshot:
        if taxonomy_id is None:
            return self.store.default_taxonomy()
        try:
            return self.store.current_taxonomy(LOCAL_OWNER_ID, taxonomy_id)
        except ValueError as exc:
            raise LedgerNotFound("Taxonomy not found.") from exc

    def status(self, import_id: str, taxonomy_id: str | None = None) -> ImportStatus:
        self.queries.import_record(LOCAL_OWNER_ID, import_id)
        return self.queries.import_status(
            LOCAL_OWNER_ID, import_id, self.taxonomy(taxonomy_id), self.classifier
        )

    def _refresh(self, import_id: str, snapshot: TaxonomySnapshot) -> None:
        offset = 0
        while ids := self.queries.import_transaction_ids(LOCAL_OWNER_ID, import_id, offset):
            self.store.resolve_transactions(LOCAL_OWNER_ID, snapshot.id, ids, self.classifier)
            offset += len(ids)

    def _process(
        self, import_id: str, snapshot: TaxonomySnapshot, *, classify: bool, max_batches: int
    ) -> RetryOutcome:
        classification = None
        try:
            # Resolve cache/human choices in short batches for the entire saved import.
            # Only a bounded pending selection can incur provider calls afterwards.
            self._refresh(import_id, snapshot)
            if classify:
                ids = self.queries.pending_import_transactions(
                    LOCAL_OWNER_ID, import_id, snapshot, self.classifier
                )
                classification = classify_transactions(
                    self.store,
                    LOCAL_OWNER_ID,
                    snapshot.id,
                    ids,
                    provider=self.provider,
                    model=self.classifier.model,
                    max_batches=max_batches,
                )
                if classification.status in {"completed", "partial", "failed"}:
                    # New suggestions may cover rows beyond the provider selection.
                    self._refresh(import_id, snapshot)
        except TaxonomyConflict:
            classification = (
                replace(
                    classification,
                    status="taxonomy_changed",
                    tags=(),
                    error="Taxonomy changed; refresh before retrying.",
                )
                if classification is not None
                else ClassificationResult(
                    "taxonomy_changed",
                    (),
                    TokenUsage(),
                    0,
                    Decimal("0"),
                    "Taxonomy changed; refresh before retrying.",
                )
            )
        except CategorizationError as exc:
            log_classification_failure(exc)
            classification = ClassificationResult(
                "failed",
                (),
                TokenUsage(),
                0,
                None,
                "Classification is unavailable; imported transactions remain saved.",
                (failure_response(exc, self.classifier.model),),
            )
        status = self.status(import_id, snapshot.taxonomy_id)
        if (
            classification is not None
            and classification.status == "completed"
            and status.pending_count
        ):
            classification = replace(classification, status="partial")
        return RetryOutcome(status, classification)

    def upload(
        self,
        raw: bytes,
        *,
        account_id: str | None = DEFAULT_ACCOUNT_ID,
        taxonomy_id: str | None = None,
        decisions: Mapping[int, str | None] | None = None,
        classify: bool = True,
        max_batches: int = 4,
    ) -> UploadOutcome:
        snapshot = self.taxonomy(taxonomy_id)
        if account_id is not None and not any(
            account.id == account_id for account in self.queries.accounts(LOCAL_OWNER_ID)
        ):
            raise LedgerNotFound("Account not found.")
        imported = import_csv(
            self.store.ledger,
            raw,
            owner_id=LOCAL_OWNER_ID,
            account_id=account_id,
            decisions=decisions,
        )
        if imported.import_id is None:
            return UploadOutcome(imported, None, None)
        processed = self._process(
            imported.import_id,
            snapshot,
            classify=classify and not imported.already_imported,
            max_batches=max_batches,
        )
        return UploadOutcome(imported, processed.status, processed.classification)

    def retry(
        self,
        import_id: str,
        *,
        taxonomy_id: str | None = None,
        classify: bool = True,
        max_batches: int = 4,
    ) -> RetryOutcome:
        self.queries.import_record(LOCAL_OWNER_ID, import_id)
        return self._process(
            import_id, self.taxonomy(taxonomy_id), classify=classify, max_batches=max_batches
        )

    def history(
        self,
        *,
        taxonomy_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
        account_id: str | None = None,
        import_id: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        direction: str | None = None,
        transaction_ids: Sequence[str] | None = None,
        category_ids: Sequence[str] | None = None,
        untagged: bool = False,
        search: str = "",
        sort: TransactionSort = "date_desc",
        source: TransactionSource | None = None,
    ) -> TransactionPage:
        return self.queries.transactions(
            LOCAL_OWNER_ID,
            self.taxonomy(taxonomy_id),
            self.classifier,
            limit=limit,
            offset=offset,
            account_id=account_id,
            import_id=import_id,
            date_from=date_from,
            date_to=date_to,
            direction=direction,
            transaction_ids=transaction_ids,
            category_ids=category_ids,
            untagged=untagged,
            search=search,
            sort=sort,
            source=source,
        )

    def dashboard(
        self,
        *,
        taxonomy_id: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        direction: str | None = None,
        search: str = "",
        category_id: str | None = None,
        untagged: bool = False,
        sort: TransactionSort = "date_desc",
        limit: int = 25,
        offset: int = 0,
        source: TransactionSource | None = None,
        returned_only: bool = False,
        counterparty: str | None = None,
    ) -> DashboardView:
        return self.queries.dashboard(
            LOCAL_OWNER_ID,
            self.taxonomy(taxonomy_id),
            self.classifier,
            date_from=date_from,
            date_to=date_to,
            direction=direction,
            search=search,
            category_id=category_id,
            untagged=untagged,
            sort=sort,
            limit=limit,
            offset=offset,
            source=source,
            returned_only=returned_only,
            counterparty=counterparty,
        )

    def insights(
        self, *, period: InsightPeriod, month: str | None, taxonomy_id: str | None = None
    ) -> InsightsView:
        return self.queries.insights(
            LOCAL_OWNER_ID,
            self.taxonomy(taxonomy_id),
            self.classifier,
            period=period,
            month=month,
            today=date.today(),
        )

    def returns(self, transaction_id: str) -> ReturnsView:
        return ReturnStore(self.store.ledger).view(LOCAL_OWNER_ID, transaction_id)

    def return_candidates(
        self, transaction_id: str, *, search: str, limit: int, offset: int
    ) -> ReturnCandidatePage:
        return ReturnStore(self.store.ledger).candidates(
            LOCAL_OWNER_ID, transaction_id, search=search, limit=limit, offset=offset
        )

    def refunds(self, transaction_id: str) -> RefundsView:
        return ReturnStore(self.store.ledger).refunds(LOCAL_OWNER_ID, transaction_id)

    def refund_targets(
        self, transaction_id: str, *, search: str, limit: int, offset: int
    ) -> RefundTargetPage:
        return ReturnStore(self.store.ledger).refund_targets(
            LOCAL_OWNER_ID, transaction_id, search=search, limit=limit, offset=offset
        )

    def add_return(
        self,
        transaction_id: str,
        amount: str,
        return_transaction_id: str | None,
        expected_revision: int,
    ) -> ReturnsView:
        return ReturnStore(self.store.ledger).add(
            LOCAL_OWNER_ID, transaction_id, amount, return_transaction_id, expected_revision
        )

    def remove_return(
        self, transaction_id: str, return_id: str, expected_revision: int
    ) -> ReturnsView:
        return ReturnStore(self.store.ledger).remove(
            LOCAL_OWNER_ID, transaction_id, return_id, expected_revision
        )

    def set_transfer(
        self, transaction_id: str, value: bool, expected_revision: int
    ) -> TransferChange:
        return TransferStore(self.store.ledger).set_transfer(
            LOCAL_OWNER_ID, transaction_id, value, expected_revision
        )

    def undo_transfer(self, batch_id: str) -> TransferChange:
        return TransferStore(self.store.ledger).undo(LOCAL_OWNER_ID, batch_id)

    def review(self) -> LedgerReview:
        return LedgerReview(self.store, self.classifier)

    def classify_review(
        self, version: str, group_ids: Sequence[str], *, max_batches: int = 4
    ) -> tuple[ReviewTaggingScope, ClassificationResult]:
        snapshot = self.taxonomy(None)
        if snapshot.id != version:
            raise TaxonomyConflict("Taxonomy changed; refresh before tagging.")
        review = self.review()
        ids, _ = review.untagged_transactions(snapshot, group_ids)
        try:
            result = classify_transactions(
                self.store,
                LOCAL_OWNER_ID,
                snapshot.id,
                ids,
                provider=self.provider,
                model=self.classifier.model,
                max_batches=max_batches,
            )
        except CategorizationError as exc:
            log_classification_failure(exc)
            result = ClassificationResult(
                "failed",
                (),
                TokenUsage(),
                0,
                None,
                "Classification is unavailable. Check provider configuration and try again.",
                (failure_response(exc, self.classifier.model),),
            )
        _, pending = review.untagged_transactions(snapshot, group_ids)
        if result.status == "completed" and pending:
            result = replace(result, status="partial")
        return ReviewTaggingScope(len(ids), pending), result

    def save_review(self, version: str, edits: Sequence[ReviewEdit]) -> ReviewSaved:
        snapshot = self.taxonomy(None)
        if snapshot.id != version:
            raise TaxonomyConflict("Taxonomy changed; refresh before saving.")
        return self.review().save(snapshot, edits)

    def review_accept_preview(self, import_id: str) -> AcceptPreview:
        return self.review().accept_preview(self.taxonomy(None), import_id)

    def accept_review(self, version: str, import_id: str, digest: str) -> ReviewSaved:
        snapshot = self.taxonomy(None)
        if snapshot.id != version:
            raise TaxonomyConflict("Taxonomy changed; refresh before saving.")
        return self.review().accept(snapshot, import_id, digest)

    def undo_review(self, batch: str) -> ReviewSaved:
        return self.review().undo(self.taxonomy(None), batch)

    def review_groups(
        self,
        *,
        search: str = "",
        direction: str = "",
        category: str = "",
        needs_review: bool = False,
        unreviewed: bool = False,
        accepted_from_ai: bool = False,
        import_id: str = "",
        account_id: str = "",
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 50,
        offset: int = 0,
        sort: ReviewSort = "group_size",
        source: TransactionSource | None = None,
    ) -> ReviewPage:
        return self.review().page(
            self.taxonomy(None),
            search=search,
            direction=direction,
            category=category,
            needs_review=needs_review,
            unreviewed=unreviewed,
            accepted_from_ai=accepted_from_ai,
            import_id=import_id,
            account_id=account_id,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
            sort=sort,
            source=source,
        )

    def review_members(
        self,
        identity: str,
        limit: int = 25,
        offset: int = 0,
        *,
        search: str = "",
        sort: TransactionSort = "date_desc",
        source: TransactionSource | None = None,
    ) -> TransactionPage:
        return self.review().members(
            self.taxonomy(None), identity, limit, offset, search=search, sort=sort, source=source
        )

    def category_context(self, transaction_id: str) -> ReviewCategoryContext:
        return self.review().category_context(self.taxonomy(None), transaction_id)

    def taxonomy_view(self) -> TaxonomyView:
        snapshot = self.taxonomy(None)
        return TaxonomyEditor(self.store).view(LOCAL_OWNER_ID, snapshot.taxonomy_id)

    def edit_taxonomy(
        self, expected_revision: int, edits: Sequence[CategoryEdit]
    ) -> TaxonomyEditResult:
        snapshot = self.taxonomy(None)
        return TaxonomyEditor(self.store).edit(
            LOCAL_OWNER_ID, snapshot.taxonomy_id, expected_revision, edits, self.classifier
        )

    def retag_preview(self, scope: RetagScope) -> RetagPreview:
        snapshot = self.taxonomy(None)
        return TaxonomyEditor(self.store).retag_candidates(
            LOCAL_OWNER_ID, snapshot.taxonomy_id, scope
        )[0]

    def retag(
        self, version: str, scope: RetagScope, *, max_batches: int = 4
    ) -> tuple[ReviewTaggingScope, ClassificationResult]:
        """Explicit, bounded AI re-tagging after a taxonomy edit; never touches human decisions."""
        snapshot = self.taxonomy(None)
        if snapshot.id != version:
            raise TaxonomyConflict("Taxonomy changed; refresh before re-tagging.")
        editor = TaxonomyEditor(self.store)
        _, ids = editor.retag_candidates(LOCAL_OWNER_ID, snapshot.taxonomy_id, scope)
        if not ids:
            return ReviewTaggingScope(0, 0), ClassificationResult(
                "completed", (), TokenUsage(), 0, Decimal("0")
            )
        try:
            result = classify_transactions(
                self.store,
                LOCAL_OWNER_ID,
                snapshot.id,
                ids,
                provider=self.provider,
                model=self.classifier.model,
                max_batches=max_batches,
                reclassify_carried=scope == "all",
            )
        except CategorizationError as exc:
            log_classification_failure(exc)
            result = ClassificationResult(
                "failed",
                (),
                TokenUsage(),
                0,
                None,
                "Classification is unavailable. Check provider configuration and try again.",
                (failure_response(exc, self.classifier.model),),
            )
        # Suggestions are shared by description, so refresh every stored tag, free of AI.
        editor.refresh_tags(LOCAL_OWNER_ID, snapshot.taxonomy_id, self.classifier)
        remaining, _ = editor.retag_candidates(LOCAL_OWNER_ID, snapshot.taxonomy_id, scope)
        if result.status == "completed" and remaining.transactions:
            result = replace(result, status="partial")
        return ReviewTaggingScope(len(ids), remaining.transactions), result
