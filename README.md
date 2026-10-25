# Transaction Categorizer

Architecture and future code organization are described in [docs/architecture.md](docs/architecture.md) and the [repository structure proposal](docs/repository-structure.md). These documents distinguish the current application from planned capabilities and refactors.

A FastAPI and React app that imports Slovenian bank CSV exports into a persistent transaction ledger. Saved human decisions and compatible AI suggestions supply tags; only uncovered `NAMEN` descriptions go to the OpenAI Responses API. CSV review tools remain available separately; CSV downloads are available through the legacy API only.

The classifier uses `gpt-6-luna` with low reasoning by default. Category definitions and examples guide classification, and `Unknown` is always available for ambiguous descriptions.

After ledger classification, the import view displays API calls, descriptions sent, input and output tokens, and estimated USD cost. The token counts come from the Responses API. Cost is calculated from configured rates and is an estimate; the OpenAI billing dashboard is authoritative.

## Privacy boundary

The AI request contains only:

- an opaque, batch-local ID;
- the text from `NAMEN`;
- the user-supplied list of allowed categories.
- category definitions and examples.

Dates, amounts, account numbers, counterparties, balances, and all other CSV fields are not sent to the AI API. API response storage is disabled with `store=False`.

## Run locally

The frontend uses React, TypeScript, Vite, Tailwind CSS v4, and shadcn/ui preset `b1tempqpk` (Base UI Luma, cyan theme, Instrument Sans, Phosphor icons). Use Node.js 24 and Python 3.14, matching CI. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) version 0.13.1 (for example, `pipx install uv==0.13.1`). GNU Make is used for shared local/CI commands.

Install the locked backend and frontend dependencies from the repository root:

```bash
make setup
```

`pyproject.toml` declares Python runtime and development dependencies; `uv.lock` records their exact resolved versions. The frontend uses `frontend/package-lock.json`. Setup fails when Python declarations and the lockfile disagree. `uv` creates `.venv` and can download Python 3.14 if needed; no manual environment activation is required. For a backend-only runtime installation, use `uv sync --locked --no-dev`.

Build the frontend before serving it through FastAPI:

```bash
cd frontend
npm ci
npm run build
cd ..
```


```bash
# Create .env with OPENAI_API_KEY set to your key.
uv run --locked uvicorn app.main:app --reload
```

The application loads `.env` automatically at startup. A value already exported in the process environment takes precedence over the corresponding `.env` value. The `.env` file is excluded from Git.

Open <http://127.0.0.1:8000> and use **Import transactions** to save a CSV to the ledger. Turn off **Use AI for descriptions without a saved tag** for a cache-only import with no AI calls. The dashboard opens on **Import**. Use the sidebar to switch to **Review** for CSV observation groups and reviewed-category uploads, or **View** for filtered, paginated ledger history. Navigation uses the shadcn sidebar matching the Base UI Luma preset. Use **Toggle Sidebar** in the header to collapse it on desktop or open its slide-out panel on narrow screens. Selecting a page closes the mobile panel; Escape also closes it and returns focus to the trigger. The header’s **Theme** selector offers Light, Dark, or System (the default); your preference is saved in this browser. Switching views preserves selected files, duplicate choices, review drafts and history filters during the page session. Review currently edits CSV observations; ledger tag editing remains future work. FastAPI serves `frontend/dist/index.html` and the generated `/assets` files. Rebuild after frontend changes.

For frontend development, keep FastAPI running on port 8000 and start Vite in a second terminal:

```bash
cd frontend
npm run dev
```

Open the URL printed by Vite (normally <http://localhost:5173>). Vite proxies `/api` and `/health` to FastAPI; no CORS configuration is needed. The Vite development server works without a production build.

The preset is recorded in `frontend/components.json` and `frontend/src/index.css`. Add matching components with `npx shadcn@latest add <component>` from `frontend/`.

## Persistent category memory

The application stores category memory in `data/category_cache.sqlite3` by default:

- Exact descriptions are deduplicated before an API request.
- AI results are reused only when the complete taxonomy, definitions, and examples match.
- Human-confirmed mappings take priority over AI results and remain valid across taxonomy changes when their category still exists.
- Matching ignores case, Unicode presentation differences, and repeated whitespace.

The **Review transaction tags** table displays NAMEN, Type, Recipient, and Select tag. Each row represents one normalized NAMEN + direction + recipient combination. Type comes from `tip` (`breme` means expense, `dobro` means income). Recipient comes from `UDELEŽENEC - NAZIV` or `recipient` and represents the sender for income. Missing context displays a dash.

The **Needs review** view starts with the most frequent unresolved groups. **Inconsistent tags** surfaces descriptions whose original tags differ across the selected file's contexts; differences may be legitimate and are retained for comparison. **All tagged** shows every group. File, text, type and tag filters preserve unsaved edits. Use the category dropdown or select groups and apply one category to the selection. Expand a row to see original tags and file/row references. **Skip for now** hides a group for the current page session until refresh; **Leave Unknown / reviewed** records an explicit reviewed decision.

Use the single **Save changes** button to save a batch atomically. A revision conflict or validation error saves none of the batch. **Undo last save** restores the previous exact rules unless newer edits would be overwritten. Exact rules apply to matching future transactions and take precedence over existing NAMEN-only mappings, which are preserved during migration. Editing a group never changes its recipient or direction. The legacy `/api/cache/categories` endpoints remain available for broad description mappings.

To import reviewed choices, use **Confirm reviewed categories**. CSVs containing direction/recipient context create exact rules, including distinct tags for the same NAMEN in different contexts. Files with only NAMEN/category retain the previous broad-mapping behavior.

The legacy `/api/recategorize/cache` endpoint accepts new bank exports and prior categorized files, uses the same resolver as new categorization, reports changed and Unknown rows, and makes no OpenAI call. Missing mappings become Unknown. During AI categorization, only uncovered descriptions are sent; transaction context remains local.

The application records file hashes, source filenames, row numbers, original NAMEN/recipient/tag values, and exact group IDs. Identical file uploads do not inflate transaction counts; different exports may overlap, so the review screen selects one file by default. The complete original CSV is not retained. Re-upload it to the legacy recategorization API to download updated tags.

On first use, the review migration creates a SQLite backup named `category_cache.sqlite3.pre-review-v1.bak` beside the configured database. Existing confirmed and AI mappings remain intact. The new tables hold observations, exact rules, revisions and Undo history. The supplied reviewed file has been imported as observations without overwriting existing choices.

The design's broader matching rules, alias suggestions and transaction-specific exceptions are later phases. The first implementation provides exact group decisions, batch review and Undo.

Schema initialization now uses ordered SQL files in `app/migrations/`. Cache, review, ledger and tags have separate ordered histories in `schema_migrations`, preserving their existing independent initialization. The baseline files adopt the existing tables without replacing their data; the historical review `PRAGMA user_version=1` marker remains unchanged. Each component's pending migrations and history records commit atomically. Applied-file checksums, contiguous versions, and unsupported versions are checked before proceeding. Do not edit applied migration files; add the next numbered file and register it in `runner.py`.

The migration runner itself does not change matching; the separate ledger foundation is described below. Before first running this version against an existing real database, obtain migration execution approval, take a consistent SQLite backup, and verify restoration on a disposable copy. Local migration tests use synthetic data only.

Set `CACHE_DB_PATH` to move the SQLite database.

The built-in cost estimator contains standard short-context pricing for `gpt-6-luna`. When selecting another model, configure all four `OPENAI_*_PRICE_PER_MILLION` variables shown in `.env.example`.

You can also call the API directly:

```bash
curl -X POST http://127.0.0.1:8000/api/categorize \
  -F 'file=@bank-export.csv' \
  -F 'categories=["Groceries","Cafés / bars","Bank fees","Income","Unknown"]' \
  --output categorized.csv
```

## CSV behavior

- Accepts UTF-8 (with or without BOM) and Windows-1250.
- Expects semicolon delimiters and the columns `DOBRO`, `BREME`, and `NAMEN` (case-insensitive).
- Requires exactly one of `DOBRO` or `BREME` on every row.
- Keeps the original decimal-comma amount spelling.
- Returns a UTF-8 BOM, semicolon-delimited CSV for spreadsheet compatibility.
- Rejects uploads larger than 10 MB.
- Automatically includes `Unknown` if it is omitted from the submitted taxonomy.

## Structured import parser (foundation)

`app.csv_service.parse_transactions` parses bank exports into immutable transaction values used by ledger ingestion and the additive HTTP API. Legacy CSV upload/download API behavior remains in place.

- Requires `RAČUN`, `DATUM VALUTE`, `DOBRO`, `BREME`, and non-empty `NAMEN`. `RAČUN` is normalized by removing whitespace and uppercasing. Header matching ignores case and surrounding whitespace; duplicate or empty headers are rejected.
- Uses `DATUM VALUTE` as the transaction date, accepting `D.M.YYYY` (including padded days/months) or `YYYY-MM-DD`, with calendar validation. `DATUM KNJIŽENJA` is optional, separately preserved booking metadata.
- Supports EUR with up to two decimal places. `VALUTA` supplies the currency when present; an absent column uses the explicit EUR default, while an empty value or unsupported currency is rejected.
- Parses decimal-comma amounts (including grouped thousands) and decimal-point amounts using `Decimal`, then converts exactly to signed integer cents within SQLite's 64-bit range. Excess precision is rejected, including trailing digits such as `1,230`. Dot-only `1.234` is treated as a decimal amount and rejected for excess precision, rather than guessed to mean thousands.
- Derives income/expense from the populated `DOBRO`/`BREME` column, independently of any explicit amount sign. Both the numeric sign and original amount text are preserved.
- Preserves original `NAMEN` and counterparty text. Counterparty comes from `UDELEŽENEC - NAZIV`, with `recipient` as a fallback; missing counterparties are `None`.
- Accepts the explicitly observed header variants `RA»UN`, `DATUM KNJIéENJA` and `UDELEéENEC - NAZIV`. This applies only to header lookup; transaction text is never repaired. Alias collisions are rejected.
- Accepts omitted trailing optional cells as empty, matching bank exports that omit their final separators. Rows must still include cells through the last required column (`RAČUN`, `DATUM VALUTE`, `DOBRO`, `BREME`, `NAMEN`, and `VALUTA` when present). Interior empty cells still require separators; values are never shifted between columns.
- Returns all transactions only after complete validation. Empty uploads, malformed quoting, blank transaction records, missing required cells, and extra columns are rejected. Row references identify the starting physical CSV line, including for quoted multiline fields.

No categories are inferred, files retained, database operations performed, or provider calls made by this parser. Upload size limits remain enforced by the existing HTTP boundary.

## Ledger storage (foundation)

`app.ledger.LedgerStore` initializes the ledger schema at an explicitly supplied database path. The additive ledger HTTP API now uses this foundation. The **Import transactions** frontend uses this ledger API; separate CSV review tools retain the existing workflow.

The ordered `ledger_001.sql` migration adds:

| Table | Stored data |
| --- | --- |
| `owners` | Explicit local ownership scope, initially `local`; this does not provide authentication. |
| `accounts` | The owner's accounts, initially one EUR account with ID `default` and display name Main account. Its bank account identifier is bound from `RAČUN` on the first successful import and unique within its owner. |
| `transactions` | Stable ID, owner/account, transaction date, optional separate booking date, direction, signed integer cents/currency, original NAMEN/counterparty/amount text, normalized matching keys, versioned non-unique financial fingerprint, and UTC creation time. |
| `imports` | Stable ID, owner/account, SHA-256 file hash, parser version, row count, ingestion status and UTC timestamps. No filenames or uploaded CSV contents. |
| `import_rows` | Import/physical-row references, owner/account, linked transaction or unresolved status, versioned fingerprint and occurrence index. |

Foreign keys prevent links across owners or accounts and reject deletion of referenced records. Missing counterparties use SQL NULL and an empty normalized key. Amounts must be SQLite integers; EUR is the only supported currency. Calendar-date validation and matching-key construction belong to the parser/application boundary. The schema indexes account/date history, transaction contexts, financial fingerprints and transaction provenance. Category indexes will be added with persisted tagging.

The same account/file hash is unique, but financial fingerprints are deliberately not unique. Distinct legitimate transactions may have identical financial fields, and multiple imports may reference one transaction. The ingestion operation enforces row-count consistency and atomic completion; table constraints alone do not perform duplicate review. The new schema never manufactures ledger transactions from old review observations.

Connections enable foreign keys, WAL and a ten-second busy timeout. The caller owns each connection and write transaction. Migration tests and ledger checks use synthetic data in disposable databases. Existing cache/review tables, mappings, revisions and Undo history remain intact. Initializing `LedgerStore` on a real database executes a migration and still requires separate execution approval, a consistent backup and verified restoration.

`ledger_002.sql` preserves existing booking dates and import links while adding a separate transaction date and account identifier. Historical rows keep a NULL transaction date and their original version-1 fingerprint; no value date is inferred from a booking date. Potential matches against these historical rows require explicit review based on direction, amount, currency and normalized description/counterparty, regardless of booking date. Explicitly linking one does not manufacture missing historical dates. Re-importing an identical completed file remains idempotent and does not backfill it.

A fully synthetic sample with the bank's complete header layout is available at [tests/fixtures/bank-export.csv](tests/fixtures/bank-export.csv). Its account and transaction values are fictional. Existing legacy `recipient` compatibility remains, but new ingestion examples use `UDELEŽENEC - NAZIV`.

## Atomic CSV ingestion (backend only)

`app.import_service.import_csv` accepts CSV bytes, a `LedgerStore`, and explicit trusted `owner_id`/`account_id` scope. It validates the complete upload (including the 10 MB bound), prepares matching keys and fingerprints, then delegates one atomic write to the SQLite adapter. It makes no AI calls and does not save tags. Legacy CSV HTTP endpoints are unchanged; `/api/ledger/imports` uses this ingestion operation.

- All rows must contain the same bank account identifier, matching the selected account. An unbound account is bound atomically on the first completed import; failed validation or overlap preview does not bind it.
- An identical account/file hash returns the existing completed import with `already_imported=True` and zero inserts, including after a process restart. Subsequent duplicate choices do not modify a completed import.
- A version-2 financial fingerprint includes transaction date (`DATUM VALUTE`), direction, exact signed cents, currency, normalized NAMEN and normalized counterparty. Normalization uses the existing NFKC/case-folding/whitespace behavior; no fuzzy matching or number stripping is added. Each identical occurrence within the incoming file has a separate occurrence index.
- Repeated identical rows in a previously unseen export create separate transactions. Existing financial fingerprints in the same owner/account scope produce candidate IDs, never automatic cross-file merges. All candidate rows require explicit choices, even when occurrence counts happen to match.
- Ambiguous overlap returns `status="needs_review"`, row references and candidate IDs with no import or transaction writes. The entire file waits for review, including its unambiguous rows. No pending CSV bytes or transaction payloads are retained; the caller must keep or re-submit the same file and any partial choices for the reviewed retry. The import UI now retains the file and offers explicit per-row link/new choices before resubmitting it.
- `decisions` maps a physical row number to an existing candidate ID, or explicitly to `None` to create a distinct transaction. Missing choices remain unresolved. Unknown rows, stale/invalid candidate selections, cross-scope references, and reuse of one transaction for multiple rows of the same import are rejected without writes.
- Account lookup, identical-import checks, candidate lookups, reviewed choices, transaction inserts, row links and import completion share one `BEGIN IMMEDIATE` transaction. Candidates are rechecked on every attempt. Concurrent identical uploads insert once; concurrent overlapping files return review rather than silently merging. Database failures roll back the complete batch and permit a clean retry.

The result contains status, import ID (only when completed), row count, inserted/reused counts, the identical-import flag and unresolved candidate rows. `reused_count` counts linked existing transactions for a new import, or all rows when returning an already-completed import. There are no automatic operation retries. Future async HTTP handlers must offload this blocking operation from the event loop.

## Versioned taxonomy and suggestion storage (backend only)

`app.tag_store.TagStore` adds the `tags_001.sql` migration in the same SQLite database. It initializes the ledger dependency for owner references, then the tag tables. These storage methods support the explicit ledger resolver below; the current CSV endpoints continue using the legacy cache. The taxonomy/suggestion methods make no AI calls; the separate resolver below persists ledger tags.

| Table | Purpose |
| --- | --- |
| `taxonomies` | Owner-scoped category collection and current revision. |
| `categories` | Stable category IDs, retained when a category is removed from the current collection. |
| `taxonomy_versions` | Immutable revision identity and fingerprint of category guidance. |
| `taxonomy_version_categories` | Exact ordered names, definitions and examples for each revision, linked to stable IDs. Current membership determines active categories. |
| `ai_suggestions` | Reusable category ID with owner, taxonomy version/fingerprint, normalized description, model, prompt version, normalization version and UTC creation time. No raw provider responses are stored. |

Create a taxonomy with `CategoryDraft(CategoryDefinition(...))`. `Unknown` is included automatically using the existing taxonomy validator. Revise it with an expected revision; stale saves raise `TaxonomyConflict` without partial writes. Existing names retain their category IDs by default. Supply the existing `category_id` in a draft to explicitly rename a category. Identical saves are no-ops. Historical snapshots retain their original guidance, names and IDs.

Suggestion methods require explicit trusted owner scope, a stored taxonomy-version ID and a `ClassifierVersion`. Callers must supply the actual model and prompt version; none is inferred from old cache records. Reads reuse only matching owner/taxonomy, full guidance fingerprint, model, prompt version and normalization version, with compatible category identity and name in the requested snapshot. Normalization version 1 uses the existing description-key algorithm; unsupported normalization versions miss on lookup and are rejected on writes. Large lookups are chunked.

Writes validate the entire suggestion batch against its requested taxonomy before committing. Conflicting normalized descriptions and categories outside that snapshot are rejected. A compatible cached suggestion is returned unchanged when a later result arrives for the same key. The original version reference remains available for provenance. Revision-scoped uniqueness allows a new suggestion when identical guidance later refers to different category identities; lookups prefer the newest compatible source revision. No AI result is promoted to a human-confirmed decision.

`clear_suggestions` deletes only the selected owner's versioned suggestions for one taxonomy. It preserves transactions, taxonomies, category IDs, legacy mappings/cache, review rules, revisions and Undo history. Legacy `confirmed_categories` and `ai_categories` remain untouched by the migration. Legacy AI entries have no known classifier provenance and are not silently copied or reused by the versioned store.

Initializing this store against real data still requires separate migration execution approval, a consistent SQLite backup and verified restoration. Tests use disposable databases and synthetic data only. HTTP/UI taxonomy editing remains a later step; the additive ledger classification endpoint is described below. Provider orchestration is described below.

## Persisted ledger tags without AI (backend only)

`TagStore.resolve_transactions(owner_id, version_id, transaction_ids, classifier)` atomically resolves and persists up to 1,000 distinct stored transactions against the current taxonomy revision. Reads and writes are chunked where needed. Invalid/foreign transaction IDs, stale taxonomy versions and oversized batches fail without partial assignments. Empty selections return no assignments. Existing CSV endpoints and frontend interactions remain unchanged.

The shared pure resolver in `app/tag_resolution.py` chooses the first applicable category in this order:

1. A stored transaction-specific override.
2. An existing exact NAMEN/direction/counterparty human rule.
3. An existing human-confirmed description mapping.
4. A compatible versioned AI suggestion.
5. Unresolved `Unknown`.

The legacy CSV resolver now delegates its precedence choice to the same pure function, retaining its existing response behavior and legacy cache compatibility. The ledger path never uses unversioned legacy AI entries. Legacy human tables belong only to the original `local` owner and are never applied to another owner. No new fuzzy, alias, recipient-only or pattern rules are introduced.

`tags_002.sql` adds `transaction_tags` (effective category, taxonomy version, source identity/revision, review state, classifier metadata and assignment revision), `transaction_overrides` (durable per-transaction decisions) and `legacy_decision_categories` (stable category bindings for known legacy decision revisions). Override editing and its manual-save/audit/Undo API are not implemented yet; resolution can read stored overrides without modifying them.

On first resolution, a legacy human category name binds exactly to an active category ID in that taxonomy. That decision revision then follows the ID through explicit category renames. Unbound legacy labels are not inferred from historical names or treated as aliases. Removed category IDs and their bindings remain stored but are ineligible while absent from the current taxonomy. Legacy rules, broad mappings and their original labels are never rewritten by resolution.

Review state is independent of category: a manual `Unknown` blocks fallback even if its review flag is false. An AI-generated `Unknown` remains unreviewed but is covered by cache, while an unresolved `Unknown` has `needs_classification=True`. Results return this distinction explicitly through their source and review flag.

Each operation holds a short SQLite write transaction while checking the current taxonomy, applicable decisions, suggestions and assignment writes. The transaction contains no provider work. Financial fields and import provenance are unchanged. Repeated identical resolutions preserve assignment revisions and timestamps; changes to category, provenance or taxonomy increment the affected assignment revision. Existing manual rules and overrides are not edited by automatic resolution.

Stored assignments are explicit resolution snapshots. Review edits and Undo become visible after re-running resolution; automatic UI synchronization remains later work. Clearing AI suggestions leaves stored assignments, source IDs, classifier metadata and historical taxonomy snapshots intact. Source IDs are explanatory values rather than cascading suggestion foreign keys, so cache maintenance cannot delete assignments or human decisions. Explicit recategorization after clearing may replace an automatic assignment with unresolved `Unknown`.

Tests use synthetic imports and disposable databases, assert no provider construction, and cover precedence, reviewed Unknown, exact context boundaries, category renames, ownership, migration preservation, revision stability and atomic rollback. Applying these migrations to real data remains a separately approved operation.

## Classification and retry of stored transactions (backend only)

`app.classification_service.classify_transactions` classifies an explicit owner-scoped selection of at most 1,000 stored transactions. Import persistence remains a separate operation; this function never inserts ledger transactions or re-runs CSV ingestion. Calling it again is the explicit retry operation. The ledger HTTP adapter and frontend import/retry controls call this operation.

Before each provider request, it resolves current human decisions and compatible suggestions, then deduplicates only uncovered NAMEN values using the existing normalization. Confirmed Unknown and cached AI Unknown are covered decisions and are not resent. A selection fully covered by decisions/cache makes no provider call and does not construct an SDK client or require credentials.

Each batch has at most 75 distinct descriptions. The default budget is four requests per operation; internal callers can explicitly select 1–14 batches. Reaching the budget returns `partial`, leaving remaining rows available for another explicit retry. `LedgerAIProvider` uses a 30-second SDK timeout and `max_retries=0`, including for rate limits and timeouts; there is no application retry loop. These controls follow the [official Python SDK documentation](https://developers.openai.com/api/reference/python) and are verified against the installed SDK with a mocked HTTP transport. Existing CSV endpoints retain their legacy provider setup.

The provider reuses the existing Responses payload builder: batch-local IDs, original NAMEN and category names/definitions/examples only, with `store=False`. Dates, amounts, counterparties, account IDs, owner identity, ledger IDs and other CSV fields remain local. Completed responses must contain exactly one allowed category per requested ID; malformed structures, extra fields, duplicate/missing IDs, invalid categories and incomplete responses are rejected. `PROMPT_VERSION` in `app/categorizer.py` identifies the actual prompt/schema contract and must change when that contract changes meaningfully.

Every valid batch is checkpointed in versioned suggestion storage before assignments are applied. Assignment writes then recheck the current taxonomy, expected stored-tag revisions and current human decisions under a short database transaction. A late response cannot overwrite newer tag revisions or human decisions. A changed taxonomy stops application; valid suggestions remain associated with the original snapshot and are not reused for incompatible guidance. No transaction is held open across the provider request.

Successful batches survive later provider failures, assignment-write failures and restarts. Retrying re-resolves from SQLite, including a saved response whose assignments were interrupted, and sends only remaining misses. Database errors propagate to the caller; already committed imports and suggestion checkpoints remain durable. A failed request with no saved result requires an explicit retry and may already have incurred provider usage; it is never automatically replayed. Concurrent requests are revision-safe when applying responses, but there is no cross-request provider-call claim/queue, so concurrent attempts can still incur duplicate provider calls for the same miss.

Results report `completed`, `partial`, `failed`, `taxonomy_changed` or `conflict`, known token usage, attempted API calls, descriptions sent and estimated USD cost. `completed` means no selected row needs classification; it does not mean all tags were reviewed or are non-Unknown. Taxonomy/revision conflicts return an empty tag snapshot and require a refresh. Failure results retain the last completed resolution snapshot. Failed requests report unavailable cost because usage may not have been returned; other estimates cover known token usage and remain estimates. Validation/configuration errors fail before provider work. Owned SDK clients are closed; injected provider/client lifetimes belong to their caller. Async HTTP handlers must offload this blocking operation.

Tests use synthetic data, disposable SQLite and stub providers/transports only. They verify privacy, bounded calls, partial recovery, explicit retries, human edits during requests, taxonomy/revision conflicts, invalid responses and durable checkpoints, without live or paid AI calls.

## Quality checks

Run the same checks as CI from the repository root:

```bash
make check
```

On first use, install the browser required by Playwright:

```bash
cd frontend
npx playwright install chromium
```

Checks can also be run separately:

```bash
make check-backend   # uv lock validation, Ruff lint/format, mypy, unittest
make check-frontend  # ESLint, unit tests, TypeScript compilation, Vite build
make check-browser  # Playwright workflows
```

Ruff checks `app/` and `tests/`. Mypy checks all application modules in `app/`, including function bodies, and requires annotated function signatures and parameterized generics. Tests are executed and linted but are not yet statically type-checked. Use `make format-backend` to apply Ruff's safe lint fixes and formatting, then review the diff. To run just the backend tests: `uv run --locked python -m unittest discover -s tests -v`.

GitHub Actions runs the backend and frontend jobs on pushes and pull requests using these same commands. CI installs dependencies from lockfiles, uses placeholder AI credentials with a local-only provider URL, and uploads browser failure artifacts for seven days. No deployment is performed. After the workflow has run on GitHub, configure branch protection to require **Backend checks** and **Frontend checks**; adding the workflow alone does not block merges.

For an approved dependency change, edit `pyproject.toml` (or use `uv add` / `uv add --dev`), run `uv lock` and `uv sync --locked`, and review both declaration and lockfile changes. Use targeted upgrades such as `uv lock --upgrade-package PACKAGE` deliberately; do not refresh unrelated dependencies. Commit `uv.lock` with Python dependency changes. The previous `requirements.txt` is replaced by this workflow.

Browser tests use synthetic CSVs and mocked API responses, covering review drafts, atomic saves, conflicts, Undo, reviewed-category uploads, sidebar navigation, and mobile layout without changing the local database or making AI calls.

## Ledger JSON API (step 10)

`app/ledger_api.py` exposes additive routes through `app/main.py`. `app/ledger_service.py` coordinates ingestion and classification; `app/ledger_queries.py` owns read SQL and `app/ledger_models.py` its domain read models. Legacy CSV/review endpoints and their frontend remain compatible. `frontend/src/lib/ledger-api.ts` provides checked transport types and request functions used by the ledger UI under `frontend/src/features/ledger/`.

| Route | Behavior |
| --- | --- |
| `GET /api/ledger/context` | Local accounts, current taxonomy snapshots, default account/taxonomy IDs. Initializes one persistent default taxonomy on first use. |
| `POST /api/ledger/imports` | Multipart `file`, optional `account_id`, `taxonomy_id`, `classify` (default true), `max_batches` (default 4, range 1–14), `decisions` (JSON array). Returns JSON ingestion result, current status and classification summary. |
| `GET /api/ledger/imports/{id}` | Current computed import coverage under optional `taxonomy_id`; no AI call or tag refresh. |
| `POST /api/ledger/imports/{id}/classify` | JSON `{taxonomy_id?, classify?: true, max_batches?: 4}`. Explicitly retry saved transactions; `classify: false` only refreshes from human decisions/cache. |
| `GET /api/ledger/transactions` | Paginated history: `limit` 1–100 (default 50), `offset` 0–1,000,000, optional `account_id`, `import_id`, `taxonomy_id`, ISO `date_from`/`date_to` inclusive, `direction` (`income`/`expense`), repeated `transaction_id` (at most 100) for scoped duplicate-candidate details. |

The server fixes ownership to the local owner; clients cannot select another owner. This is a local single-user API, not authenticated multi-user access. Database/provider operations run outside the asynchronous event loop. Routes construct `TagStore` against `CACHE_DB_PATH` (default `data/category_cache.sqlite3`); **using these routes on real data initializes the approved migrations and requires separate execution approval, a consistent backup and verified restoration first**. No real database has been migrated to verify this step.

CSV bytes are bounded at 10 MB and validated completely before financial writes. CSV filenames/content are not persisted by this API. New imports return **201**; identical completed uploads return **200**, refresh cache-only and never automatically repeat provider work. Ambiguous overlap returns **409** with `imported.status: "needs_review"`, candidate transaction IDs and no new import/transaction writes. Resubmit the file with `decisions: [{"row_number": 2, "transaction_id": "candidate-id"}]` to link an existing transaction, or a null transaction ID to explicitly create a separate event. Row numbers include the header. Nothing is persisted for an unresolved preview.

Uploads remain saved when classification fails. A successful HTTP upload response may therefore contain `classification.status: "failed"` or `"partial"`; inspect this field and `status.pending_count`. Explicit retry operates on the saved import ID. It makes at most the requested number of non-retried provider calls and selects at most 1,000 pending transactions; cache-only passes before and after classification cover the entire import in short batches, including repeated descriptions outside that selection. Larger unfinished imports require another explicit retry. Concurrent classification requests can still duplicate provider charges; no worker, durable job, or cross-request provider-call claim is implemented.

Import `status` describes persistence; `classification_status` describes current coverage (`pending`, `partial`, `completed`). Covered `Unknown` can be a valid human or AI decision; `unknown_count` and `reviewed_count` remain separate. GETs never call the provider. Statuses are computed snapshots, not durable job/progress records. Failed-attempt diagnostics and token totals are returned by the POST rather than stored as import history.

History returns `entries`, `total`, `limit`, `offset`, ordered by transaction date descending then ID descending. `amount` is a signed decimal string with exactly two places, preserving any explicit CSV sign; `direction` independently carries income/expense. The frontend does not convert ledger amounts to floating point. Historical rows without a value date retain null `transaction_date` and sort last. Incompatible tag projections (taxonomy/classifier/source changes, higher-priority human decisions, deleted suggestions) are returned as `tag: null`, with `tag_stale: true` when a stored projection exists. Refresh via cache-only classification before reviewing those tags. A page and its count share a read snapshot; offset pages can shift when other requests import transactions.

Missing/out-of-owner records return **404**, invalid CSV/decisions/filters **422**, oversized files **413**, taxonomy/revision conflicts **409**, and unavailable storage **503**. A 503 can occur after ingestion commits; retry the identical file or use a known import ID rather than assuming the import was rolled back. The TypeScript client preserves decimal strings, validates response states, and treats duplicate-review 409 responses as data. Integration tests exercise real HTTP/services with disposable SQLite and a stub AI provider; no live provider calls are required.

## Ledger frontend (step 11)

The dashboard sidebar provides **Import**, **Review**, and **View**. Import contains **Import transactions**; View contains **Saved transactions**. Import settings and category definitions come from `/api/ledger/context`. Choose an account, select a CSV (maximum 10 MB), and decide whether uncovered descriptions may use AI. **Import CSV** stores transactions and then classifies; it does not generate a download or add CSV columns. The default/active ledger taxonomy is read-only in this step.

A successful upload shows inserted/linked counts and the latest saved import's tagged, pending, reviewed and Unknown counts. Failed or budget-limited classification leaves these transactions saved. **Continue AI tagging** explicitly retries only the saved import, with at most four provider requests per click. **Apply saved tags** refreshes from human decisions/cache with no AI call; **Check import status** only reads current coverage. Identical files, including renamed copies, show an already-imported message and trigger no automatic AI retry. There is no automatic retry loop.

Overlapping files show **Review possible duplicates** with CSV row numbers and the existing transactions' descriptions, value dates, amounts, directions and counterparties. Choices start unselected; select an existing event or explicitly create a separate event for every conflicting row, then use **Import with these choices**. Ten conflict rows are shown per page; choices survive paging, history filtering and failed saves. Candidate details are fetched through owner-scoped, bounded history queries. If those reads fail, reload matching transactions before linking one. The selected file and choices stay in browser memory until replaced or the page is closed/reloaded; CSV bytes and filenames are not stored in the ledger.

Saved history loads independently, 25 transactions per page, with inclusive value-date and direction filters. It shows original descriptions, counterparty, account, decimal amount, booking date when available, tag source and review state. Reads make no AI call. Request results from superseded filters are ignored. Filters/history errors do not erase upload drafts or the latest saved import. Refreshing the page restores history; the latest-import status panel is session-only. To resume classification after a reload, re-upload the same CSV to retrieve its existing import and then choose **Continue AI tagging**. Existing manual review edits become visible after **Apply saved tags**; ledger-specific manual editing/automatic synchronization remains a later step.

Verification includes the standard mocked browser workflows and a separate real-API suite:

```bash
# From frontend/, with the locked Python environment and uv available:
npx playwright test --config playwright.ledger.config.ts
```

The separate configuration owns servers on 8006/5176, refuses existing servers, and uses `tests/ledger_browser_server.py`, which creates its own disposable database and injects a synthetic provider. It tests an intentionally failed first classification, persistence, explicit retry, renamed-file idempotency, explicit overlap choices, reload and desktop/mobile history. It makes no live AI calls and never uses a configured real database. Vite uses `API_PROXY_TARGET` to point this fixture at its owned backend; the normal development default remains `http://127.0.0.1:8000`. The standard `make check-browser` suite intercepts every ledger request, so it cannot accidentally reach a developer's running backend.
