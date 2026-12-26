# Code map

Where things live today. Read this instead of searching the tree. It records current paths only; [repository-structure.md](repository-structure.md) holds placement rules and the proposed (not yet existing) layout. When you add, rename, or remove a module, route, migration, or test file, update the matching row in the same change.

## Backend (`app/`, flat layout)

Entry point: `app.main:app` (`uvicorn app.main:app`). Layering: HTTP handler → service → domain/pure rules → store (SQL).

### Current ledger flow (put new work here)

| Module | Owns | Tests |
| --- | --- | --- |
| `ledger_api.py` | `/api/ledger/*` routes, request validation, error mapping | `test_ledger_api.py` |
| `ledger_service.py` | Coordinates upload, classify, review, history for the API | `test_ledger_api.py` |
| `ledger_models.py` | Pydantic/typed response and request models for the ledger API | `test_ledger_api.py` |
| `ledger_queries.py` | Read-only SQL: history, dashboard and insights aggregates, review groups | `test_ledger_api.py`, `test_ledger_review.py`, `test_insights.py` |
| `insights.py` | Pure month rules: partial months, period comparison, category trends and month-over-usual change | `test_insights.py` |
| `ledger.py` | `LedgerStore`: schema access, atomic ingestion, duplicate candidates, tombstone skipping | `test_ledger.py` |
| `import_service.py` | Import orchestration over CSV parse + ledger write | `test_import_service.py` |
| `import_rules.py` | Automatic occurrence matching and explicit duplicate choices (`plan_import`); `PLACEHOLDER_COUNTERPARTY_KEYS`: a pending `POS terminal` row is linked to the executed row (same value date, direction, amount, currency, NAMEN) and its counterparty/fingerprint rewritten in `ledger.py` | `test_import_service.py` |
| `csv_service.py` | Bank CSV decoding, column validation, decimal amounts; a negative BREME is income | `test_csv_service.py`, `test_negative_breme.py` |
| `negative_breme_repair.py` | Manually run, backed-up repair of earlier negative-BREME expenses (dry run by default) | `test_negative_breme.py` |
| `tag_store.py` | Versioned taxonomy, AI suggestions, confirmed rules, tag resolution I/O | `test_tag_store.py`, `test_ledger_tags.py` |
| `tag_resolution.py` | Pure precedence: human rule > broad mapping > AI; confirmed Unknown blocks AI | `test_ledger_tags.py` |
| `taxonomy.py` | Category definitions, normalization, fingerprints | `test_taxonomy.py` |
| `classification_service.py` | Bounded AI classification, safe response diagnostics and outcome logging; never runs on recategorize | `test_classification_service.py` |
| `ai_provider.py` | Provider adapter (`LedgerAIProvider`); payload is NAMEN + taxonomy only | `test_classification_service.py` |
| `ledger_review.py` | Atomic combined category + transfer review save, revision conflicts, Undo; accept-AI-tags preview/batch and owner-scoped untagged selection | `test_ledger_review.py` |
| `taxonomy_editor.py` | Atomic category edit (rename, add, recolor, delete) with tag re-resolution, AI-suggestion carry-forward, deletion clean-up and re-tag candidate selection | `test_taxonomy_editor.py` |
| `category_colors.py` | Pure color rules: validation, legacy chart colors, distinct automatic assignment | `test_taxonomy_editor.py` |
| `transfer_store.py` | Per-transaction own-account transfer markers and Undo | `test_transfers.py` |
| `transaction_edit.py` | One atomic save of a transaction's name, category (whole exact group) and transfer marker | `test_transaction_edit.py` |
| `transaction_names.py` | Per-transaction display names with independent revision | `test_transaction_names.py` |
| `transaction_returns.py` | Returns on a purchase (linked incoming transaction or typed amount), candidates from either side, revision-checked add/remove | `test_transaction_returns.py` |
| `manual_transactions.py` | Hand-entered transactions: preview, atomic create with category decision | `test_manual_transactions.py` |
| `transaction_deletion.py` | Permanent atomic delete of any transaction and its per-transaction history; tombstone for imported rows; keeps category memory | `test_transaction_deletion.py` |

### Legacy description-only flow (compatibility only; do not add features)

| Module | Owns | Tests |
| --- | --- | --- |
| `main.py` | App assembly, static files, legacy `/api/categorize`, `/api/cache/*`, `/api/review/*`, `/api/recategorize/cache` | `test_api.py` |
| `review.py` | `ReviewStore`: legacy groups, decisions, batches, Undo | `test_review.py` |
| `cache.py` | `CategoryCache`: description-keyed category memory | `test_cache.py` |
| `categorizer.py` | `OpenAICategorizer`, token usage and price estimates | `test_categorizer.py` |

### Shared

`frontend_assets.py` serves public PWA manifest, worker, offline page and allowlisted icons, without accessing the ledger. Tests: `test_frontend_assets.py`. Routes: `GET /manifest.webmanifest`, `/sw.js`, `/offline.html`, `/icons/{name}` (fixed public filenames only).

`config.py` loads environment (`load_environment`); tests in `test_config.py`.

### Migrations (`app/migrations/`, ordered per history, run by `runner.py`)

Applied files are immutable; add a new numbered file instead of editing one. Tests: `test_migrations.py`, `test_review_migration_upgrade.py`; legacy-schema fixture `tests/legacy_schema.sql`; `tests/old_schema.py` lets current code seed pre-`ledger_005` fixtures.

| History | Files | Purpose |
| --- | --- | --- |
| cache | `cache_001` | Legacy confirmed categories |
| review | `review_001` | Legacy review imports, observations, decisions, batches |
| ledger | `ledger_001` owners/accounts/imports/transactions; `_002` account number; `_003` `is_internal_transfer` + transfer history; `_004` `display_name`; `_005` `source`, `deleted_at`; `_006` `deleted_transactions` tombstones; `_007` `transaction_returns`, `returns_revision` | Permanent ledger |
| tags | `tags_001` taxonomies/suggestions; `_002` transaction overrides; `_003` combined review batches; `_004` taxonomy scope and stable category identity; `_005` review batch `origin` (`person` or `ai_accept`); `_006` `category_colors`, `ai_suggestions.carried_from`, `taxonomy_change_log` | Tag memory and combined review |

### HTTP routes

Ledger (`ledger_api.py`, prefix `/api/ledger`): `GET /context`; upload `POST` (imports; `detect_account` picks or creates the account from RAČUN); `GET /imports/{id}`; `POST /imports/{id}/classify`; `GET /transactions` (search, sort, direction and any-of `category_id`/`untagged` before pagination); `GET /dashboard` (optional exact `counterparty`); `GET /insights` (`period` 3/6/12/all, `month` to compare); `GET /transactions/{id}/category-context`; `GET|PUT /taxonomy` (categories with colors; atomic edit); `GET /taxonomy/retag-preview`; `POST /taxonomy/retag` (explicit bounded AI re-tag, never touches human decisions); `POST /transactions/preview`, `POST /transactions` (manual entries), `DELETE /transactions/{id}` (any transaction, permanent; `source` filters transaction lists, dashboard and review groups); `PUT /transactions/{id}` (atomic name, category and transfer edit); `PUT /transactions/{id}/name`; `PUT /transactions/{id}/transfer`; `GET|POST /transactions/{id}/returns`, `DELETE /transactions/{id}/returns/{return_id}`, `GET /transactions/{id}/return-candidates`, `GET /transactions/{id}/refunds`, `GET /transactions/{id}/refund-targets`; `POST /transfer-changes/{batch}/undo`; `GET /review/groups` (filters include `import_id`, `unreviewed`, `accepted_from_ai`, member-date/amount sort); `GET /review/accept-preview`; `POST /review/accept`; `POST /review/classify` (explicit bounded AI tagging of untagged group members); `GET /review/groups/{group}/transactions` (search and sort within the fixed group); `POST /review/changes`; `POST /review/changes/{batch}/undo`.

Legacy (`main.py`): `GET /health`, `POST /api/categorize`, `POST /api/cache/confirm`, `GET|PUT /api/cache/categories`, `PUT /api/cache/categories/batch`, `GET /api/review/groups`, `POST /api/review/changes`, `POST /api/review/changes/{batch}/undo`, `POST /api/recategorize/cache`.

## Frontend (`frontend/src/`)

| Path | Owns | Tests |
| --- | --- | --- |
| `App.tsx` | Indigo shell, Dashboard/Insights/Import/Review/History navigation, owns active drafts | `e2e/workflows.spec.ts` |
| `lib/ledger-api.ts` | Checked ledger transport and response validation (mirror of `ledger_models.py`) | `tests/ledger-api.test.ts` |
| `lib/api.ts` | Legacy API client | `e2e/workflows.spec.ts` |
| `lib/taxonomy.ts`, `lib/tag-validation.ts` | Category list and draft validation (feedback only; backend validates) | `tests/tag-validation.test.ts` |
| `components/review-panel.tsx` | Unified Review table (large, ~970 lines: grep for the symbol you need) | `tests/ledger-review.test.ts`, `e2e/workflows.spec.ts`, `e2e/transfers.spec.ts`, `e2e/review-tagging.spec.ts` |
| `components/upload-panel.tsx` | Legacy CSV categorize upload | `e2e/workflows.spec.ts` |
| `lib/pwa.ts`, `public/sw.js`, `public/offline.html`, `public/manifest.webmanifest`, `public/icons/` | Production PWA registration, install metadata/icons and a data-free offline reconnect page; API responses are never cached | `e2e/pwa.spec.ts`, backend `test_frontend_assets.py` |
| `index.css`, `assets/fonts/` | Design tokens, local licensed Inter/Manrope fonts, responsive and dark appearance | `e2e/workflows.spec.ts` |
| `lib/category-color.ts` | Stable category colors for bands and transaction chips (presentation only) | `e2e/dashboard.spec.ts` |
| `features/insights/` | Insights page: period, headline tiles, cash flow, category trends, what changed, top merchants, biggest expenses; hand-built charts, pure `values` helpers | `tests/insights.test.ts`, `e2e/insights.spec.ts` |
| `components/ui/` | shadcn-style primitives (incl. `multi-select-field`); no domain knowledge | none |
| `features/ledger/transaction-filters.tsx` | Shared search, signed amount/value-date sorting and optional type selector for all ledger lists | `e2e/ledger.spec.ts`, `e2e/dashboard.spec.ts`, `e2e/workflows.spec.ts` |
| `features/ledger/` | Import (`ledger-panel`, `use-ledger-upload`, `accept-suggestions`), duplicates, history (incl. category multi-select filter), row/detail views, `edit-transaction.tsx` (single edit popup), `retry-tagging.tsx` Review AI action/activity log | `e2e/ledger.spec.ts`, `e2e/transaction-names.spec.ts`, `e2e/review-tagging.spec.ts` |
| `features/ledger/add-transaction.tsx`, `manual-draft.ts`, `delete-transaction.tsx`, `source-badge.tsx` | Manual entry dialog and draft, delete confirmation (all sources), Manual badge | `e2e/manual-transactions.spec.ts` |
| `features/ledger/manage-returns.tsx` (purchase side), `mark-refund.tsx` (incoming side), shared `return-dialog.tsx`, `return-note.tsx`, `features/dashboard/fully-returned.tsx` | Return and refund dialogs, reduced-amount note, separate list of fully returned purchases | `e2e/returns.spec.ts`, `tests/ledger-api.test.ts` |
| `features/categories/` | Categories page: searchable `category-list` plus `category-editor` (list-and-editor layout, sticky save bar; `categories-page` owns drafts, pure `category-draft` holds status/search/sort/validation), post-save `retag-offer`, shared server colors (`category-colors` provider/hooks) and `category-badge` | `tests/category-draft.test.ts`, `e2e/categories.spec.ts` |
| `features/dashboard/` | Filters, split totals, category bands and mini-bars, transaction list | `tests/dashboard.test.ts`, `e2e/dashboard.spec.ts` |

Real-API browser check: `e2e/ledger.integration.ts` with `playwright.ledger.config.ts` and `tests/ledger_browser_server.py` (disposable database, stub provider). Other Playwright specs mock the API. The standard Playwright configuration also runs `e2e/pwa.spec.ts` against its owned production build/preview on port 5177; it checks installability, offline cache privacy, reconnect, development isolation and waiting updates.

## Docs

Deployment: root `Dockerfile` (frontend/dependency/runtime stages), `.dockerignore` (allowlisted context), `compose.yaml` (single container and durable volume), `.github/workflows/container.yml` (push/PR image build and smoke test; main/`v*` pushes publish a multi-arch image to GHCR), `deploy/container_smoke.py` (isolated synthetic import and recreation check). `.github/workflows/ci.yml` runs backend checks only; frontend and browser checks are local.

| Doc | Use when |
| --- | --- |
| [../GLOSSARY.md](../GLOSSARY.md) | Meaning of project terms (NAMEN, context, fingerprint, tombstone, partial month, ...) |
| [architecture.md](architecture.md) | Product boundaries, ADRs, approval checkpoint |
| [deployment.md](deployment.md) | Docker/Compose operation, container CI and production SQLite migration/rollback plan |
| [dev-server-db-migration.md](dev-server-db-migration.md) | Step-by-step runbook for copying the local database to a server |
| [ledger-review-design.md](ledger-review-design.md) | Review/matching/transfer behavior and rollout |
| [repository-structure.md](repository-structure.md) | Placing/moving modules, dependency rules |
| [design/design.md](design/design.md) | UI visual work only |
| [current-features-designer-brief.md](current-features-designer-brief.md) | UI design briefing only |
| [manual-tagging-design.md](manual-tagging-design.md) | Historical rationale; mostly superseded |
