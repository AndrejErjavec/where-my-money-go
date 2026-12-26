from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.category_colors import COLOR_PATTERN
from app.classification_service import ClassificationResult, ProviderResponse
from app.import_rules import MAX_UPLOAD_BYTES, ImportResult
from app.insights import InsightPeriod
from app.ledger import DEFAULT_ACCOUNT_ID, LOCAL_OWNER_ID
from app.ledger_models import (
    AccountView,
    DashboardView,
    InsightsView,
    LedgerNotFound,
    ManualTransactionConflict,
    RefundsView,
    RefundTargetPage,
    ReturnCandidatePage,
    ReturnConflict,
    ReturnsView,
    ReviewSort,
    TransactionNameChange,
    TransactionNameConflict,
    TransactionPage,
    TransactionSort,
    TransactionSource,
    TransactionView,
    TransferChange,
    TransferConflict,
)
from app.ledger_review import (
    AcceptPreview,
    ReviewCategoryContext,
    ReviewEdit,
    ReviewPage,
    ReviewSaved,
)
from app.ledger_service import LedgerService, RetryOutcome, UploadOutcome
from app.manual_transactions import ContextPreview, ManualEntry
from app.migrations.runner import MigrationError
from app.tag_resolution import TagRevisionConflict
from app.tag_store import TagStore
from app.taxonomy import CategoryDefinition, TaxonomyConflict, TaxonomySnapshot
from app.taxonomy_editor import CategoryEdit, RetagScope, TaxonomyEditResult, TaxonomyView
from app.transaction_edit import CategoryEdit as TransactionCategoryEdit
from app.transaction_edit import NameEdit, TransferEdit

router = APIRouter(prefix="/api/ledger", tags=["ledger"])


def get_ledger_service() -> LedgerService:
    with translate_errors():
        return LedgerService(
            TagStore(os.environ.get("CACHE_DB_PATH") or "data/category_cache.sqlite3")
        )


Service = Annotated[LedgerService, Depends(get_ledger_service)]


class StatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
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
    classification_status: Literal["completed", "partial", "pending"]


class ClassificationResponse(BaseModel):
    status: Literal["completed", "partial", "failed", "taxonomy_changed", "conflict"]
    api_calls: int
    input_tokens: int
    output_tokens: int
    descriptions_sent: int
    estimated_cost_usd: str | None
    error: str | None
    provider_responses: tuple[ProviderResponse, ...] = ()

    @classmethod
    def from_result(cls, result: ClassificationResult | None) -> ClassificationResponse | None:
        if result is None:
            return None
        return cls(
            status=result.status,
            api_calls=result.usage.api_calls,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            descriptions_sent=result.descriptions_sent,
            estimated_cost_usd=str(result.estimated_cost_usd)
            if result.estimated_cost_usd is not None
            else None,
            error=result.error,
            provider_responses=result.provider_responses,
        )


class UploadResponse(BaseModel):
    imported: ImportResult
    status: StatusResponse | None
    classification: ClassificationResponse | None

    @classmethod
    def from_outcome(cls, outcome: UploadOutcome) -> UploadResponse:
        return cls(
            imported=outcome.imported,
            status=StatusResponse.model_validate(outcome.status) if outcome.status else None,
            classification=ClassificationResponse.from_result(outcome.classification),
        )


class RetryResponse(BaseModel):
    status: StatusResponse
    classification: ClassificationResponse | None

    @classmethod
    def from_outcome(cls, outcome: RetryOutcome) -> RetryResponse:
        return cls(
            status=StatusResponse.model_validate(outcome.status),
            classification=ClassificationResponse.from_result(outcome.classification),
        )


class ContextResponse(BaseModel):
    default_account_id: str
    default_taxonomy_id: str
    accounts: tuple[AccountView, ...]
    taxonomies: tuple[TaxonomySnapshot, ...]


class DuplicateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_number: Annotated[int, Field(strict=True, ge=2)]
    transaction_id: Annotated[str, Field(min_length=1, max_length=128)] | None


DecisionList = Annotated[list[DuplicateDecision], Field(max_length=100_000)]
decision_adapter: TypeAdapter[list[DuplicateDecision]] = TypeAdapter(DecisionList)


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    taxonomy_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    classify: bool = True
    max_batches: Annotated[int, Field(strict=True, ge=1, le=14)] = 4


@contextmanager
def translate_errors() -> Iterator[None]:
    try:
        yield
    except LedgerNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except (
        TaxonomyConflict,
        TagRevisionConflict,
        TransferConflict,
        TransactionNameConflict,
        ManualTransactionConflict,
        ReturnConflict,
    ) as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except MigrationError as exc:
        raise HTTPException(503, str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(
            503, "Ledger storage is unavailable. Retry using the same file or import ID."
        ) from exc


@router.get("/context")
def context(service: Service) -> ContextResponse:
    with translate_errors():
        snapshot = service.taxonomy(None)
        return ContextResponse(
            default_account_id=DEFAULT_ACCOUNT_ID,
            default_taxonomy_id=snapshot.taxonomy_id,
            accounts=service.queries.accounts(LOCAL_OWNER_ID),
            taxonomies=service.store.taxonomies(LOCAL_OWNER_ID),
        )


@router.post(
    "/imports",
    status_code=201,
    responses={200: {"model": UploadResponse}, 409: {"model": UploadResponse}},
)
async def upload(
    service: Service,
    response: Response,
    file: Annotated[UploadFile, File()],
    account_id: Annotated[str, Form(min_length=1, max_length=128)] = DEFAULT_ACCOUNT_ID,
    detect_account: Annotated[bool, Form()] = False,
    taxonomy_id: Annotated[str | None, Form(max_length=128)] = None,
    classify: Annotated[bool, Form()] = True,
    max_batches: Annotated[int, Form(ge=1, le=14)] = 4,
    decisions: Annotated[str, Form(max_length=1_048_576)] = "[]",
) -> UploadResponse:
    try:
        if not file.filename or not file.filename.lower().endswith(".csv"):
            raise HTTPException(422, "Upload a CSV file.")
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "CSV file exceeds the 10 MB limit.")
        try:
            parsed = decision_adapter.validate_json(decisions)
        except ValidationError as exc:
            raise HTTPException(
                422, "Invalid duplicate decisions; use row_number and transaction_id (or null)."
            ) from exc
        links = {item.row_number: item.transaction_id for item in parsed}
        if len(links) != len(parsed):
            raise HTTPException(422, "Duplicate decisions must contain each row at most once.")
        with translate_errors():
            outcome = await run_in_threadpool(
                service.upload,
                raw,
                account_id=None if detect_account else account_id,
                taxonomy_id=taxonomy_id,
                decisions=links,
                classify=classify,
                max_batches=max_batches,
            )
        if outcome.imported.status == "needs_review":
            response.status_code = 409
        elif outcome.imported.already_imported:
            response.status_code = 200
        return UploadResponse.from_outcome(outcome)
    finally:
        await file.close()


@router.get("/imports/{import_id}")
def import_status(
    import_id: str, service: Service, taxonomy_id: str | None = None
) -> StatusResponse:
    with translate_errors():
        return StatusResponse.model_validate(service.status(import_id, taxonomy_id))


@router.post("/imports/{import_id}/classify")
def retry(import_id: str, body: RetryRequest, service: Service) -> RetryResponse:
    with translate_errors():
        return RetryResponse.from_outcome(
            service.retry(
                import_id,
                taxonomy_id=body.taxonomy_id,
                classify=body.classify,
                max_batches=body.max_batches,
            )
        )


@router.get("/transactions")
def transactions(
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    taxonomy_id: str | None = None,
    account_id: str | None = None,
    import_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    direction: Literal["income", "expense"] | None = None,
    search: Annotated[str, Query(max_length=200)] = "",
    sort: TransactionSort = "date_desc",
    transaction_id: Annotated[list[str] | None, Query(max_length=100)] = None,
    category_id: Annotated[list[str] | None, Query(max_length=100)] = None,
    untagged: bool = False,
    source: TransactionSource | None = None,
) -> TransactionPage:
    with translate_errors():
        return service.history(
            taxonomy_id=taxonomy_id,
            limit=limit,
            offset=offset,
            account_id=account_id,
            import_id=import_id,
            date_from=date_from,
            date_to=date_to,
            direction=direction,
            transaction_ids=transaction_id,
            category_ids=category_id,
            untagged=untagged,
            search=search,
            sort=sort,
            source=source,
        )


class ManualPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    namen: Annotated[str, Field(min_length=1, max_length=500)]
    direction: Literal["income", "expense"]
    counterparty: Annotated[str, Field(max_length=200)] | None = None


class ManualTransactionRequest(ManualPreviewRequest):
    id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    account_id: Annotated[str, Field(min_length=1, max_length=128)]
    date: date
    amount: Annotated[str, Field(strict=True, max_length=16)]
    category_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    is_internal_transfer: Annotated[bool, Field(strict=True)] = False
    context_revision: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None


# POST keeps descriptions out of request URLs and access logs.
@router.post("/transactions/preview")
def preview_transaction(body: ManualPreviewRequest, service: Service) -> ContextPreview:
    with translate_errors():
        return service.manual_preview(body.namen, body.direction, body.counterparty)


@router.post("/transactions", status_code=201, responses={200: {"model": TransactionView}})
def add_transaction(
    body: ManualTransactionRequest, service: Service, response: Response
) -> TransactionView:
    with translate_errors():
        created, view = service.add_transaction(
            ManualEntry(
                body.id,
                body.account_id,
                body.date,
                body.direction,
                body.amount,
                body.namen,
                body.counterparty,
                body.category_id,
                body.is_internal_transfer,
                body.context_revision,
            )
        )
    if not created:
        response.status_code = 200
    return view


@router.delete("/transactions/{transaction_id}", status_code=204)
def delete_transaction(transaction_id: str, service: Service) -> None:
    with translate_errors():
        service.delete_transaction(transaction_id)


@router.get("/dashboard")
def dashboard(
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    taxonomy_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    direction: Literal["income", "expense"] | None = None,
    search: Annotated[str, Query(max_length=200)] = "",
    category_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    untagged: bool = False,
    sort: TransactionSort = "date_desc",
    source: TransactionSource | None = None,
    returned_only: bool = False,
    counterparty: Annotated[str | None, Query(min_length=1, max_length=500)] = None,
) -> DashboardView:
    with translate_errors():
        return service.dashboard(
            taxonomy_id=taxonomy_id,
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


@router.get("/insights")
def insights(
    service: Service,
    period: InsightPeriod = "12",
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
    taxonomy_id: str | None = None,
) -> InsightsView:
    with translate_errors():
        return service.insights(period=period, month=month, taxonomy_id=taxonomy_id)


class ReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Annotated[str, Field(strict=True, max_length=16)]
    return_transaction_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    expected_revision: Annotated[int, Field(strict=True, ge=0, lt=9_007_199_254_740_991)]


@router.get("/transactions/{transaction_id}/returns")
def transaction_returns(transaction_id: str, service: Service) -> ReturnsView:
    with translate_errors():
        return service.returns(transaction_id)


@router.get("/transactions/{transaction_id}/return-candidates")
def return_candidates(
    transaction_id: str,
    service: Service,
    search: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> ReturnCandidatePage:
    with translate_errors():
        return service.return_candidates(transaction_id, search=search, limit=limit, offset=offset)


# The incoming side of the same records; saving goes through the purchase's returns routes.
@router.get("/transactions/{transaction_id}/refunds")
def transaction_refunds(transaction_id: str, service: Service) -> RefundsView:
    with translate_errors():
        return service.refunds(transaction_id)


@router.get("/transactions/{transaction_id}/refund-targets")
def refund_targets(
    transaction_id: str,
    service: Service,
    search: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> RefundTargetPage:
    with translate_errors():
        return service.refund_targets(transaction_id, search=search, limit=limit, offset=offset)


@router.post("/transactions/{transaction_id}/returns", status_code=201)
def add_return(transaction_id: str, body: ReturnRequest, service: Service) -> ReturnsView:
    with translate_errors():
        return service.add_return(
            transaction_id, body.amount, body.return_transaction_id, body.expected_revision
        )


@router.delete("/transactions/{transaction_id}/returns/{return_id}")
def remove_return(
    transaction_id: str,
    return_id: str,
    service: Service,
    expected_revision: Annotated[int, Query(ge=0, lt=9_007_199_254_740_991)],
) -> ReturnsView:
    with translate_errors():
        return service.remove_return(transaction_id, return_id, expected_revision)


@router.get("/transactions/{transaction_id}/category-context")
def transaction_category_context(transaction_id: str, service: Service) -> ReviewCategoryContext:
    with translate_errors():
        return service.category_context(transaction_id)


class TransactionNameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Annotated[str, Field(strict=True, min_length=1, max_length=200)] | None
    expected_revision: Annotated[int, Field(strict=True, ge=0, lt=9_007_199_254_740_991)]


@router.put("/transactions/{transaction_id}/name")
def rename_transaction(
    transaction_id: str, body: TransactionNameRequest, service: Service
) -> TransactionNameChange:
    with translate_errors():
        return service.rename_transaction(transaction_id, body.display_name, body.expected_revision)


class NameEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Annotated[str, Field(strict=True, min_length=1, max_length=200)] | None
    expected_revision: Annotated[int, Field(strict=True, ge=0, lt=9_007_199_254_740_991)]


class CategoryEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Annotated[str, Field(min_length=1, max_length=200)]
    group_revision: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    taxonomy_version: Annotated[str, Field(min_length=1, max_length=128)]


class TransferEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_internal_transfer: Annotated[bool, Field(strict=True)]
    expected_revision: Annotated[int, Field(strict=True, ge=0, le=9_007_199_254_740_991)]


class TransactionEditRequest(BaseModel):
    """Omitted or null parts are left unchanged."""

    model_config = ConfigDict(extra="forbid")
    name: NameEditRequest | None = None
    category: CategoryEditRequest | None = None
    transfer: TransferEditRequest | None = None


@router.put("/transactions/{transaction_id}")
def edit_transaction(
    transaction_id: str, body: TransactionEditRequest, service: Service
) -> TransactionView:
    with translate_errors():
        return service.edit_transaction(
            transaction_id,
            taxonomy_version=body.category.taxonomy_version if body.category else None,
            name=NameEdit(body.name.display_name, body.name.expected_revision)
            if body.name
            else None,
            category=TransactionCategoryEdit(body.category.category, body.category.group_revision)
            if body.category
            else None,
            transfer=TransferEdit(
                body.transfer.is_internal_transfer, body.transfer.expected_revision
            )
            if body.transfer
            else None,
        )


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_internal_transfer: Annotated[bool, Field(strict=True)]
    expected_revision: Annotated[int, Field(strict=True, ge=0, le=9_007_199_254_740_991)]


@router.put("/transactions/{transaction_id}/transfer")
def set_transfer(transaction_id: str, body: TransferRequest, service: Service) -> TransferChange:
    with translate_errors():
        return service.set_transfer(
            transaction_id, body.is_internal_transfer, body.expected_revision
        )


@router.post("/transfer-changes/{batch_id}/undo")
def undo_transfer(batch_id: str, service: Service) -> TransferChange:
    with translate_errors():
        return service.undo_transfer(batch_id)


class IndividualTransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_id: Annotated[str, Field(min_length=1, max_length=128)]
    value: Annotated[bool, Field(strict=True)]


class ReviewEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    revision: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    category: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    transfer: Annotated[bool, Field(strict=True)] | None = None
    transfers: Annotated[list[IndividualTransferRequest], Field(max_length=1000)] = []


class ReviewSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    taxonomy_version: Annotated[str, Field(min_length=1, max_length=128)]
    edits: Annotated[list[ReviewEditRequest], Field(min_length=1, max_length=100)]


class ReviewClassifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    taxonomy_version: Annotated[str, Field(min_length=1, max_length=128)]
    group_ids: Annotated[
        list[Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]], Field(min_length=1, max_length=100)
    ]
    max_batches: Annotated[int, Field(strict=True, ge=1, le=4)] = 4


class ReviewClassifyResponse(BaseModel):
    selected_count: int
    pending_count: int
    classification: ClassificationResponse


@router.post("/review/classify")
def classify_review(body: ReviewClassifyRequest, service: Service) -> ReviewClassifyResponse:
    with translate_errors():
        scope, result = service.classify_review(
            body.taxonomy_version, body.group_ids, max_batches=body.max_batches
        )
        classification = ClassificationResponse.from_result(result)
        assert classification is not None
        return ReviewClassifyResponse(
            selected_count=scope.selected_count,
            pending_count=scope.pending_count,
            classification=classification,
        )


@router.get("/review/groups")
def ledger_review_groups(
    service: Service,
    search: Annotated[str, Query(max_length=200)] = "",
    direction: Literal["", "income", "expense"] = "",
    category: Annotated[str, Query(max_length=200)] = "",
    needs_review: bool = False,
    unreviewed: bool = False,
    accepted_from_ai: bool = False,
    import_id: Annotated[str, Query(max_length=128)] = "",
    account_id: Annotated[str, Query(max_length=128)] = "",
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    sort: ReviewSort = "group_size",
    source: TransactionSource | None = None,
) -> ReviewPage:
    with translate_errors():
        return service.review_groups(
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


@router.get("/review/groups/{group_id}/transactions")
def ledger_review_members(
    group_id: str,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    search: Annotated[str, Query(max_length=200)] = "",
    sort: TransactionSort = "date_desc",
    source: TransactionSource | None = None,
) -> TransactionPage:
    with translate_errors():
        return service.review_members(
            group_id, limit, offset, search=search, sort=sort, source=source
        )


@router.post("/review/changes")
def ledger_review_save(body: ReviewSaveRequest, service: Service) -> ReviewSaved:
    with translate_errors():
        return service.save_review(
            body.taxonomy_version,
            [
                ReviewEdit(
                    e.id,
                    e.revision,
                    e.category,
                    e.transfer,
                    tuple((t.transaction_id, t.value) for t in e.transfers),
                )
                for e in body.edits
            ],
        )


class ReviewAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    taxonomy_version: Annotated[str, Field(min_length=1, max_length=128)]
    import_id: Annotated[str, Field(min_length=1, max_length=128)]
    digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


@router.get("/review/accept-preview")
def ledger_review_accept_preview(
    service: Service, import_id: Annotated[str, Query(min_length=1, max_length=128)]
) -> AcceptPreview:
    with translate_errors():
        return service.review_accept_preview(import_id)


@router.post("/review/accept")
def ledger_review_accept(body: ReviewAcceptRequest, service: Service) -> ReviewSaved:
    with translate_errors():
        return service.accept_review(body.taxonomy_version, body.import_id, body.digest)


@router.post("/review/changes/{batch_id}/undo")
def ledger_review_undo(batch_id: str, service: Service) -> ReviewSaved:
    with translate_errors():
        return service.undo_review(batch_id)


class CategoryResponse(BaseModel):
    id: str
    name: str
    description: str
    examples: list[str]
    color: str
    transaction_count: int


class TaxonomyResponse(BaseModel):
    taxonomy_id: str
    version_id: str
    revision: int
    categories: list[CategoryResponse]

    @classmethod
    def from_view(cls, view: TaxonomyView) -> TaxonomyResponse:
        return cls(
            taxonomy_id=view.snapshot.taxonomy_id,
            version_id=view.snapshot.id,
            revision=view.snapshot.revision,
            categories=[
                CategoryResponse(
                    id=c.id,
                    name=c.definition.name,
                    description=c.definition.description,
                    examples=list(c.definition.examples),
                    color=c.color,
                    transaction_count=c.transaction_count,
                )
                for c in view.categories
            ],
        )


class RemovedCategoryResponse(BaseModel):
    id: str
    name: str
    transaction_count: int


class TaxonomyEditResponse(BaseModel):
    taxonomy: TaxonomyResponse
    changed: bool
    added: list[str]
    removed: list[RemovedCategoryResponse]
    cleared_decisions: int

    @classmethod
    def from_result(cls, result: TaxonomyEditResult) -> TaxonomyEditResponse:
        return cls(
            taxonomy=TaxonomyResponse.from_view(result.view),
            changed=result.changed,
            added=list(result.added),
            removed=[
                RemovedCategoryResponse(id=r.id, name=r.name, transaction_count=r.transaction_count)
                for r in result.removed
            ],
            cleared_decisions=result.cleared_decisions,
        )


class CategoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    name: Annotated[str, Field(min_length=1, max_length=80)]
    description: Annotated[str, Field(min_length=1, max_length=500)]
    examples: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=80)]], Field(max_length=10)
    ] = []
    color: Annotated[str, Field(pattern=COLOR_PATTERN.pattern)] | None = None


class TaxonomyEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: Annotated[int, Field(strict=True, ge=1)]
    categories: Annotated[list[CategoryRequest], Field(min_length=1, max_length=100)]


@router.get("/taxonomy")
def get_taxonomy(service: Service) -> TaxonomyResponse:
    with translate_errors():
        return TaxonomyResponse.from_view(service.taxonomy_view())


@router.put("/taxonomy")
def edit_taxonomy(body: TaxonomyEditRequest, service: Service) -> TaxonomyEditResponse:
    with translate_errors():
        result = service.edit_taxonomy(
            body.expected_revision,
            [
                CategoryEdit(
                    c.id, CategoryDefinition(c.name, c.description, tuple(c.examples)), c.color
                )
                for c in body.categories
            ],
        )
        return TaxonomyEditResponse.from_result(result)


class RetagPreviewResponse(BaseModel):
    scope: RetagScope
    transactions: int
    descriptions: int
    estimated_api_calls: int


@router.get("/taxonomy/retag-preview")
def retag_preview(service: Service, scope: RetagScope = "all") -> RetagPreviewResponse:
    with translate_errors():
        preview = service.retag_preview(scope)
        return RetagPreviewResponse(
            scope=preview.scope,
            transactions=preview.transactions,
            descriptions=preview.descriptions,
            estimated_api_calls=preview.estimated_api_calls,
        )


class RetagRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    taxonomy_version: Annotated[str, Field(min_length=1, max_length=128)]
    scope: RetagScope
    max_batches: Annotated[int, Field(strict=True, ge=1, le=4)] = 4


@router.post("/taxonomy/retag")
def retag(body: RetagRequest, service: Service) -> ReviewClassifyResponse:
    with translate_errors():
        scope, result = service.retag(
            body.taxonomy_version, body.scope, max_batches=body.max_batches
        )
        classification = ClassificationResponse.from_result(result)
        assert classification is not None
        return ReviewClassifyResponse(
            selected_count=scope.selected_count,
            pending_count=scope.pending_count,
            classification=classification,
        )
