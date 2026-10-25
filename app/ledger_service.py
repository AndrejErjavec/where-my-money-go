from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from app.categorizer import PROMPT_VERSION, CategorizationError, TokenUsage
from app.classification_service import (
    ClassificationProvider,
    ClassificationResult,
    classify_transactions,
)
from app.import_rules import ImportResult
from app.import_service import import_csv
from app.ledger import DEFAULT_ACCOUNT_ID, LOCAL_OWNER_ID
from app.ledger_models import ImportStatus, LedgerNotFound, TransactionPage
from app.ledger_queries import LedgerQueries
from app.tag_store import TagStore
from app.taxonomy import ClassifierVersion, TaxonomyConflict, TaxonomySnapshot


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
        except CategorizationError:
            classification = ClassificationResult(
                "failed",
                (),
                TokenUsage(),
                0,
                None,
                "Classification is unavailable; imported transactions remain saved.",
            )
        status = self.status(import_id, snapshot.taxonomy_id)
        if (
            classification is not None
            and classification.status == "completed"
            and status.pending_count
        ):
            classification = ClassificationResult(
                "partial",
                classification.tags,
                classification.usage,
                classification.descriptions_sent,
                classification.estimated_cost_usd,
            )
        return RetryOutcome(status, classification)

    def upload(
        self,
        raw: bytes,
        *,
        account_id: str = DEFAULT_ACCOUNT_ID,
        taxonomy_id: str | None = None,
        decisions: Mapping[int, str | None] | None = None,
        classify: bool = True,
        max_batches: int = 4,
    ) -> UploadOutcome:
        snapshot = self.taxonomy(taxonomy_id)
        if not any(account.id == account_id for account in self.queries.accounts(LOCAL_OWNER_ID)):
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
        )
