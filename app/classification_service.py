from __future__ import annotations

import logging
import os
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol

from app.cache import description_key
from app.categorizer import PROMPT_VERSION, CategorizationError, TokenPrices, TokenUsage
from app.tag_resolution import ResolvedTag, TagRevisionConflict
from app.tag_store import TagStore
from app.taxonomy import CategoryDefinition, ClassifierVersion, TaxonomyConflict

logger = logging.getLogger(__name__)
# Emit tagging outcomes under the standard uvicorn launch too, without enabling
# verbose SDK/HTTP logging or duplicating records through ancestor handlers.
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False


def diagnostic_id(value: object) -> str | None:
    """Only bounded opaque provider IDs may enter diagnostics or logs."""
    return (
        value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) else None
    )


@dataclass(frozen=True)
class ProviderItem:
    id: str
    namen: str
    category: str


@dataclass(frozen=True)
class ProviderResponse:
    status: Literal["success", "error"]
    model: str
    items: tuple[ProviderItem, ...] = ()
    response_id: str | None = None
    request_id: str | None = None
    http_status: int | None = None
    error_type: str | None = None
    error: str | None = None


class BatchAssignments(dict[str, str]):
    def __init__(self, assignments: Mapping[str, str], response: ProviderResponse):
        super().__init__(assignments)
        self.response = response


class ProviderFailure(CategorizationError):
    def __init__(self, response: ProviderResponse):
        super().__init__(response.error)
        self.response = response


def failure_response(exc: CategorizationError, model: str) -> ProviderResponse:
    if isinstance(exc, ProviderFailure):
        return exc.response
    cause: BaseException = exc
    # Wrapped SDK failures retain their status and request ID, never their text/body.
    while cause.__cause__ is not None:
        if getattr(cause, "status_code", None) is not None or type(cause).__module__.startswith(
            "openai"
        ):
            break
        cause = cause.__cause__
    status = getattr(cause, "status_code", None)
    return ProviderResponse(
        "error",
        model,
        request_id=diagnostic_id(getattr(cause, "request_id", None)),
        http_status=status if isinstance(status, int) and 100 <= status <= 599 else None,
        error_type=type(cause).__name__,
        error="OpenAI tagging failed. Check provider configuration or try again explicitly.",
    )


def log_classification_failure(exc: CategorizationError) -> None:
    response = failure_response(exc, "")
    logger.warning(
        "Classification failed: %s; cause=%s status=%s request_id=%s",
        type(exc).__name__,
        response.error_type,
        response.http_status,
        response.request_id,
    )


class ClassificationProvider(Protocol):
    @property
    def classifier(self) -> ClassifierVersion: ...

    def classify_batch(
        self,
        descriptions: Sequence[str],
        categories: Sequence[CategoryDefinition],
        usage: TokenUsage,
    ) -> Mapping[str, str]: ...


@dataclass(frozen=True)
class ClassificationResult:
    status: Literal["completed", "partial", "failed", "taxonomy_changed", "conflict"]
    tags: tuple[ResolvedTag, ...]
    usage: TokenUsage
    descriptions_sent: int
    estimated_cost_usd: Decimal | None
    error: str | None = None
    provider_responses: tuple[ProviderResponse, ...] = ()


def classify_transactions(
    store: TagStore,
    owner_id: str,
    version_id: str,
    transaction_ids: Sequence[str],
    *,
    provider: ClassificationProvider | None = None,
    model: str | None = None,
    batch_size: int = 75,
    max_batches: int = 4,
    reclassify_carried: bool = False,
) -> ClassificationResult:
    """Explicit classification/retry of stored rows; never invokes ingestion.

    Each attempt re-resolves current decisions/cache. Valid responses checkpoint
    before assignment. Calls are bounded and there are no automatic retries.
    With ``reclassify_carried`` it also re-asks descriptions whose AI tag was only
    copied across a taxonomy edit; human decisions are never re-asked.
    """
    if not 1 <= batch_size <= 75 or not 1 <= max_batches <= 14:
        raise ValueError("Use a batch size of 1–75 and a budget of 1–14 batches.")
    classifier = (
        provider.classifier
        if provider
        else ClassifierVersion(
            model or os.environ.get("OPENAI_MODEL", "gpt-6-luna"),
            PROMPT_VERSION,
        )
    )
    if model is not None and model != classifier.model:
        raise ValueError("Requested model does not match the provider classifier.")
    if classifier.normalization_version != 1:
        raise ValueError("Unsupported description normalization version.")
    snapshot = store.get_version(owner_id, version_id)
    definitions = [category.definition for category in snapshot.categories]
    # Configuration errors must be detected before a potentially paid request.
    prices = TokenPrices.for_model(classifier.model)
    usage = TokenUsage()
    descriptions_sent = 0
    attempts = 0
    tags: tuple[ResolvedTag, ...] = ()
    owned_provider = None
    responses: list[ProviderResponse] = []

    def result(
        status: Literal["completed", "partial", "failed", "taxonomy_changed", "conflict"],
        error: str | None = None,
    ) -> ClassificationResult:
        # A failed/timed-out request may have incurred usage the client never received.
        cost = (
            None
            if status == "failed"
            else Decimal("0")
            if usage.api_calls == 0
            else prices.estimate(usage)
            if prices
            else None
        )
        logger.log(
            logging.WARNING
            if status in {"failed", "conflict", "taxonomy_changed"}
            else logging.INFO,
            "Tagging result: status=%s api_calls=%d descriptions=%d",
            status,
            usage.api_calls,
            descriptions_sent,
        )
        return ClassificationResult(
            status, tags, usage, descriptions_sent, cost, error, tuple(responses)
        )

    try:
        while True:
            try:
                tags = store.resolve_transactions(owner_id, version_id, transaction_ids, classifier)
            except TaxonomyConflict:
                tags = ()
                return result(
                    "taxonomy_changed", "Taxonomy changed; refresh before retrying classification."
                )
            names = store.transaction_descriptions(owner_id, transaction_ids)
            stale: set[str] = set()
            if reclassify_carried:
                stale = store.carried_suggestion_ids(
                    owner_id,
                    [
                        tag.decision.source_id
                        for tag in tags
                        if tag.decision.source == "ai" and tag.decision.source_id
                    ],
                )

            def wanted(tag: ResolvedTag) -> bool:
                return tag.needs_classification or tag.decision.source_id in stale

            uncovered = {
                description_key(names[tag.transaction_id]): names[tag.transaction_id]
                for tag in tags
                if wanted(tag)
            }
            if not uncovered:
                return result("completed")
            if attempts == max_batches:
                return result("partial")
            batch = list(uncovered.values())[:batch_size]
            batch_keys = {description_key(description) for description in batch}
            selected = [
                tag
                for tag in tags
                if wanted(tag) and description_key(names[tag.transaction_id]) in batch_keys
            ]
            if provider is None:
                from app.ai_provider import LedgerAIProvider

                owned_provider = LedgerAIProvider(classifier.model)
                provider = owned_provider
            attempts += 1
            descriptions_sent += len(batch)
            try:
                assignments = provider.classify_batch(batch, definitions, usage)
                if set(assignments) != set(batch) or any(
                    name not in {definition.name for definition in definitions}
                    for name in assignments.values()
                ):
                    raise CategorizationError(
                        "The AI response did not match the requested descriptions and taxonomy."
                    )
            except CategorizationError as exc:
                responses.append(failure_response(exc, classifier.model))
                log_classification_failure(exc)
                return result(
                    "failed",
                    "Classification failed; imported transactions and completed batches remain saved.",
                )
            metadata = assignments.response if isinstance(assignments, BatchAssignments) else None
            response = ProviderResponse(
                "success",
                classifier.model,
                tuple(
                    ProviderItem(str(index), name, assignments[name])
                    for index, name in enumerate(batch)
                ),
                response_id=metadata.response_id if metadata else None,
                request_id=metadata.request_id if metadata else None,
            )
            responses.append(response)
            logger.info(
                "Tagging success: descriptions=%d request_id=%s response_id=%s",
                len(batch),
                response.request_id,
                response.response_id,
            )
            store.store_suggestions(
                owner_id, version_id, assignments, classifier, replace_carried=reclassify_carried
            )
            try:
                store.resolve_transactions(
                    owner_id,
                    version_id,
                    [tag.transaction_id for tag in selected],
                    classifier,
                    expected_revisions={tag.transaction_id: tag.revision for tag in selected},
                )
            except TaxonomyConflict:
                tags = ()
                return result(
                    "taxonomy_changed",
                    "Taxonomy changed; suggestions were saved for their original version.",
                )
            except TagRevisionConflict:
                tags = ()
                return result(
                    "conflict",
                    "Tags changed; suggestions were saved without overwriting newer assignments.",
                )
    except sqlite3.Error as exc:
        logger.error("Tagging storage error: type=%s", type(exc).__name__)
        raise
    finally:
        if owned_provider is not None:
            owned_provider.close()
