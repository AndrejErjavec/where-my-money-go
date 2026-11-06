from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.cache import CategoryCache, description_key
from app.categorizer import CategorizationError, CategorizationResult, OpenAICategorizer, TokenUsage
from app.csv_service import (
    CsvValidationError,
    ParsedCsv,
    original_tags,
    parse_and_transform,
    parse_confirmed_categories,
    parse_for_recategorization,
    parse_transaction_context,
    render_csv,
)
from app.frontend_assets import router as frontend_router
from app.ledger_api import router as ledger_router
from app.review import (
    GroupUpdateData,
    ReviewConflict,
    ReviewStore,
    SaveResult,
    UndoResult,
    group_id,
)
from app.taxonomy import (
    DEFAULT_CATEGORIES,
    REVIEW_CATEGORY,
    CategoryDefinition,
    normalize_categories,
    taxonomy_fingerprint,
)

app = FastAPI(title="Transaction Categorizer", version="1.0.0")
app.include_router(ledger_router)
app.include_router(frontend_router)
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets", check_dir=False), name="assets")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class CategoryUpdate(BaseModel):
    namen: str
    category: str


class CategoryUpdates(BaseModel):
    updates: list[CategoryUpdate]


class GroupUpdate(BaseModel):
    id: str
    category: str
    revision: int
    reviewed: bool = True


class GroupUpdates(BaseModel):
    updates: list[GroupUpdate]


def category_cache() -> CategoryCache:
    return CategoryCache()


def default_categories() -> list[CategoryDefinition]:
    return normalize_categories(DEFAULT_CATEGORIES)


def parse_categories(raw: str | None) -> list[CategoryDefinition]:
    if raw is None or not raw.strip():
        return default_categories()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = [item.strip() for item in raw.replace("\n", ",").split(",")]
    if not isinstance(parsed, list):
        raise ValueError("Categories must be a JSON array or a comma-separated list.")
    return normalize_categories(parsed)


@app.get("/", response_class=FileResponse)
def index() -> FileResponse:
    path = FRONTEND_DIR / "index.html"
    if not path.is_file():
        raise HTTPException(
            status_code=503,
            detail="Frontend is not built. Run npm ci && npm run build in frontend/, or use the Vite development server.",
        )
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/categorize")
async def categorize_csv(
    file: UploadFile = File(...),
    categories: str | None = Form(default=None),
) -> Response:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a .csv file.")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV may not exceed 10 MB.")

    try:
        parsed = parse_and_transform(raw)
        allowed = parse_categories(categories)
        namen_field = next(field for field in parsed.fieldnames if field.casefold() == "namen")
        descriptions = [row[namen_field] for row in parsed.rows]
        cache = category_cache()
        review = ReviewStore(cache)
        context = parse_transaction_context(raw)
        review.import_csv(raw, file.filename)
        fingerprint = taxonomy_fingerprint(allowed)
        names = {c.name for c in allowed}
        resolved = review.resolve(context, fingerprint, names, missing=None)
        unseen = [description for description, tag in zip(descriptions, resolved) if tag is None]
        if unseen:
            result = OpenAICategorizer(cache=cache).categorize_with_usage(unseen, allowed)
            generated = iter(result.categories)
            tags = [next(generated) if tag is None else tag for tag in resolved]
        else:
            tags = [tag for tag in resolved if tag is not None]
            result = CategorizationResult(
                categories=tags,
                usage=TokenUsage(),
                model=os.getenv("OPENAI_MODEL", "gpt-6-luna"),
                unique_descriptions=len(set(descriptions)),
                application_cache_hits=len(set(descriptions)),
                descriptions_sent=0,
                estimated_cost_usd=Decimal("0"),
            )
        categorized = ParsedCsv(
            rows=[
                {**row, "category": category}
                for row, category in zip(parsed.rows, tags, strict=True)
            ],
            fieldnames=parsed.fieldnames,
        )
        cache.store_context(context)
    except (CsvValidationError, CategorizationError, ValueError, StopIteration) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    stem = Path(file.filename).stem
    headers = {
        "Content-Disposition": f'attachment; filename="{stem}-categorized.csv"',
        "X-OpenAI-Model": result.model,
        "X-OpenAI-API-Calls": str(result.usage.api_calls),
        "X-OpenAI-Input-Tokens": str(result.usage.input_tokens),
        "X-OpenAI-Cached-Input-Tokens": str(result.usage.cached_input_tokens),
        "X-OpenAI-Cache-Write-Tokens": str(result.usage.cache_write_tokens),
        "X-OpenAI-Output-Tokens": str(result.usage.output_tokens),
        "X-OpenAI-Reasoning-Tokens": str(result.usage.reasoning_tokens),
        "X-OpenAI-Total-Tokens": str(result.usage.total_tokens),
        "X-Application-Cache-Hits": str(len(set(descriptions)) - result.descriptions_sent),
        "X-Descriptions-Sent": str(result.descriptions_sent),
        "X-Unique-Descriptions": str(len(set(descriptions))),
        "X-Estimated-Cost-USD": (
            f"{result.estimated_cost_usd:.8f}"
            if result.estimated_cost_usd is not None
            else "unavailable"
        ),
    }
    return Response(render_csv(categorized), media_type="text/csv; charset=utf-8", headers=headers)


@app.post("/api/cache/confirm")
async def confirm_categories(file: UploadFile = File(...)) -> dict[str, int]:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a reviewed .csv file.")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV may not exceed 10 MB.")
    try:
        context = parse_transaction_context(raw)
        cache = category_cache()
        review = ReviewStore(cache)
        # Description-only files retain compatibility with the existing import API.
        if all(not direction and not recipient for _, direction, recipient in context):
            assignments = parse_confirmed_categories(raw)
            count = cache.confirm(assignments)
            review.import_csv(raw, file.filename)
        else:
            tags = original_tags(raw)
            assignments = {}
            for item, tag in zip(context, tags, strict=True):
                if not tag:
                    raise CsvValidationError("Every reviewed row must have a category.")
                gid = group_id(*item)
                if gid in assignments and assignments[gid] != tag:
                    raise CsvValidationError(
                        "Conflicting categories for one exact transaction group. Use the review table to inspect it."
                    )
                assignments[gid] = tag
            allowed = {c.name for c in default_categories()}
            if any(tag not in allowed for tag in assignments.values()):
                raise CsvValidationError("Choose categories from the current taxonomy.")
            import_id = review.import_csv(raw, file.filename)
            entries = review.state(taxonomy_fingerprint(default_categories()), allowed, import_id)[
                "entries"
            ]
            updates: list[GroupUpdateData] = [
                dict(id=g["id"], category=assignments[g["id"]], revision=g["revision"])
                for g in entries
            ]
            count = review.save(updates, allowed)["saved"]
        cache.store_context(context)
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (CsvValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"confirmed": count}


@app.get("/api/cache/categories")
def cached_categories() -> dict[str, object]:
    taxonomy = default_categories()
    allowed = {category.name for category in taxonomy}
    entries = category_cache().list_categories(
        taxonomy_fingerprint(taxonomy), allowed, REVIEW_CATEGORY
    )
    return {
        "categories": [category.name for category in taxonomy],
        "unknown_count": sum(entry.category == REVIEW_CATEGORY for entry in entries),
        "entries": [
            {
                "namen": entry.namen,
                "category": entry.category,
                "source": entry.source,
                "type": entry.type,
                "recipient": entry.recipient,
            }
            for entry in entries
        ],
    }


@app.put("/api/cache/categories")
def update_cached_category(update: CategoryUpdate = Body(...)) -> dict[str, str]:
    namen = update.namen.strip()
    category = update.category.strip()
    allowed = {definition.name for definition in default_categories()}
    if not namen:
        raise HTTPException(status_code=422, detail="NAMEN is required.")
    if category not in allowed:
        raise HTTPException(status_code=422, detail="Choose a category from the current taxonomy.")
    category_cache().confirm({namen: category})
    return {"namen": namen, "category": category}


@app.put("/api/cache/categories/batch")
def update_cached_categories(batch: CategoryUpdates) -> dict[str, int]:
    allowed = {definition.name for definition in default_categories()}
    assignments: dict[str, str] = {}
    normalized: dict[str, str] = {}
    for update in batch.updates:
        namen, category = update.namen.strip(), update.category.strip()
        if not namen or category not in allowed:
            raise HTTPException(
                status_code=422,
                detail="Each edit requires NAMEN and a category from the current taxonomy.",
            )
        key = description_key(namen)
        if key in normalized and normalized[key] != category:
            raise HTTPException(
                status_code=422, detail="Conflicting edits for the same NAMEN value."
            )
        normalized[key] = category
        assignments[namen] = category
    return {"saved": category_cache().confirm(assignments)}


@app.get("/api/review/groups")
def review_groups(import_id: str | None = None) -> dict[str, Any]:
    taxonomy = default_categories()
    try:
        result = ReviewStore(category_cache()).state(
            taxonomy_fingerprint(taxonomy), {c.name for c in taxonomy}, import_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**result, "categories": [c.name for c in taxonomy]}


@app.post("/api/review/changes")
def save_group_changes(batch: GroupUpdates) -> SaveResult:
    try:
        return ReviewStore(category_cache()).save(
            [
                GroupUpdateData(
                    id=update.id,
                    category=update.category,
                    revision=update.revision,
                    reviewed=update.reviewed,
                )
                for update in batch.updates
            ],
            {c.name for c in default_categories()},
        )
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/review/changes/{batch_id}/undo")
def undo_group_changes(batch_id: str) -> UndoResult:
    try:
        return ReviewStore(category_cache()).undo(batch_id)
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/recategorize/cache")
async def recategorize_from_cache(file: UploadFile = File(...)) -> Response:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a .csv file.")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV may not exceed 10 MB.")
    try:
        parsed = parse_for_recategorization(raw)
        taxonomy = default_categories()
        allowed = {category.name for category in taxonomy}
        namen_field = next(field for field in parsed.fieldnames if field.casefold() == "namen")
        descriptions = [row[namen_field] for row in parsed.rows]
        cache = category_cache()
        review = ReviewStore(cache)
        context = parse_transaction_context(raw)
        review.import_csv(raw, file.filename)
        resolved = review.resolve(context, taxonomy_fingerprint(taxonomy), allowed, missing=None)
        tags = [tag if tag is not None else REVIEW_CATEGORY for tag in resolved]
        categorized = ParsedCsv(
            rows=[{**row, "category": tag} for row, tag in zip(parsed.rows, tags, strict=True)],
            fieldnames=parsed.fieldnames,
        )
        cache.store_context(context)
    except (CsvValidationError, StopIteration) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    unique_count = len(set(descriptions))
    hits = len({description for description, tag in zip(descriptions, resolved) if tag is not None})
    stem = Path(file.filename).stem.removesuffix("-categorized")
    headers = {
        "Content-Disposition": f'attachment; filename="{stem}-recategorized.csv"',
        "X-Application-Cache-Hits": str(hits),
        "X-Unique-Descriptions": str(unique_count),
        "X-Cache-Misses": str(unique_count - hits),
        "X-Changed-Rows": str(sum(old != new for old, new in zip(original_tags(raw), tags))),
        "X-Unresolved-Rows": str(sum(tag == REVIEW_CATEGORY for tag in tags)),
    }
    return Response(render_csv(categorized), media_type="text/csv; charset=utf-8", headers=headers)
