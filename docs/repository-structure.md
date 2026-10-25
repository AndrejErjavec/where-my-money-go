# Repository structure proposal

## Status and intent

This is the proposed structure for the next refactor, based on the boundaries in [architecture.md](architecture.md). Existing application modules have not been moved. The approved migration foundation is implemented in `app/migrations/` (runner and ordered SQL files). The approved ledger storage and atomic ingestion adapter is implemented in `app/ledger.py`, with orchestration in `app/import_service.py` and pure duplicate-choice rules in `app/import_rules.py`. Versioned taxonomy/suggestion storage is implemented in `app/tag_store.py` with domain value types in `app/taxonomy.py`. Explicit ledger tag resolution uses `app/tag_store.py` and shared pure precedence in `app/tag_resolution.py`. Backend classification/retry orchestration is in `app/classification_service.py`, with its provider adapter in `app/ai_provider.py`. Additive ledger HTTP routes are in `app/ledger_api.py`, coordinated by `app/ledger_service.py`; read queries and models live in `app/ledger_queries.py` and `app/ledger_models.py`. The checked web transport is in `frontend/src/lib/ledger-api.ts`; the ledger UI lives in `frontend/src/features/ledger/`, with upload requests/state separate from duplicate and history rendering. Other paths below remain proposed. Review this proposal before authorizing implementation; approval of the design does not authorize a schema migration, new dependencies, or new product capabilities.

Keep one Git repository with `app/` for the Python backend and `frontend/` for the web client. Keep the Python project and lockfile at the root and the frontend package and lockfile under `frontend/`. Neither directory is a Git submodule. Keep one backend deployment and one SQLite database for the current product scope.

The immediate problem is mixed responsibilities: `app/main.py` coordinates HTTP, categorization, and storage; `app/review.py` combines matching, SQL, initialization, and review operations; the frontend review panel combines requests, drafts, filtering, and rendering. Extract these responsibilities incrementally while preserving the existing API, data, and matching behavior.

The backend uses explicit layers, with feature-named modules inside each layer. This makes framework and I/O dependencies visible, at the cost of touching several modules for a cross-cutting feature. Feature-only backend folders would keep related files together but make dependency direction less obvious in the current mixed modules. Reconsider feature packages within a layer as it grows; the dependency rules remain the same. The frontend uses feature folders because UI requests, drafts, and components change together.

## Target for existing capabilities

The tree describes destinations, not a requirement to create empty folders or every listed file immediately. Keep a module together until its responsibilities justify splitting it. Python package directories include `__init__.py`; those files are omitted below for readability.

```text
transaction-categorizer/
├── AGENTS.md                    # Shared workflow, invariants, approval gates
├── README.md                    # Current behavior, setup, check commands
├── Makefile                     # Stable entry points for local checks and CI
├── pyproject.toml               # Backend dependencies and quality configuration
├── uv.lock
├── .python-version
├── .env.example                 # Safe configuration template
├── .github/workflows/ci.yml
├── docs/
│   ├── architecture.md          # Product boundaries and architecture decisions
│   ├── repository-structure.md  # This proposal and placement rules
│   └── manual-tagging-design.md # Review rationale and explicitly future features
├── app/
│   ├── main.py                  # Application assembly; retain app.main:app
│   ├── config.py                # Validated environment configuration
│   ├── api/
│   │   ├── dependencies.py      # Construct/inject services and request scope
│   │   ├── schemas/             # Pydantic request/response models, by feature
│   │   │   ├── review.py
│   │   │   └── categorization.py
│   │   └── routes/
│   │       ├── review.py
│   │       ├── categorization.py
│   │       ├── legacy_cache.py  # Preserve existing description-only API
│   │       └── health.py
│   ├── application/             # Use cases; coordinate rules and I/O
│   │   ├── review.py            # Read review state, save a batch, undo
│   │   ├── categorization.py    # Categorize/recategorize uploaded files
│   │   └── ports.py             # Only the I/O contracts these use cases need
│   ├── domain/                  # Pure Python models, rules, and domain errors
│   │   ├── review.py            # Context identities, precedence, conflict rules
│   │   ├── taxonomy.py          # Definitions, normalization, fingerprints
│   │   └── categorization.py    # Suggestions, usage, cost/value models
│   └── adapters/                # Concrete external formats and systems
│       ├── csv.py               # Bank CSV decoding, validation, rendering
│       ├── openai.py            # Approved payload, SDK calls, output validation
│       └── sqlite/
│           ├── connection.py   # Connection options and transaction lifetime
│           ├── review.py       # Observations, decisions, batches, atomic SQL
│           └── suggestions.py  # Legacy mappings and reusable AI suggestions
├── tests/
│   ├── unit/                   # Pure rules and use cases with fake I/O
│   ├── integration/            # Real SQLite, HTTP handlers, adapter contracts
│   └── fixtures/               # Synthetic CSVs and historical-schema builders
├── frontend/
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.ts
│   ├── playwright.config.ts
│   ├── src/
│   │   ├── main.tsx
│   │   ├── App.tsx             # Screen composition and application providers
│   │   ├── index.css
│   │   ├── api/
│   │   │   └── client.ts       # HTTP/error/download mechanics, no feature state
│   │   ├── features/
│   │   │   ├── review/
│   │   │   │   ├── review-panel.tsx
│   │   │   │   ├── api.ts      # Review requests and transport types
│   │   │   │   ├── drafts.ts   # Draft transitions, selection, conflict handling
│   │   │   │   ├── types.ts    # Feature state types, not duplicate API schemas
│   │   │   │   └── components/ # Split table/filter/batch controls as needed
│   │   │   ├── imports/
│   │   │   │   ├── upload-panel.tsx
│   │   │   │   └── api.ts
│   │   │   └── taxonomy/
│   │   │       └── validation.ts
│   │   ├── components/
│   │   │   ├── ui/             # Existing reusable UI primitives
│   │   │   └── theme-provider.tsx
│   │   └── lib/utils.ts        # Small, genuinely shared utilities
│   ├── tests/                 # Existing Node-based pure TypeScript tests
│   └── e2e/                   # Existing Playwright UI workflows with API mocks
└── data/                       # Ignored local runtime data; never fixtures
```

## Backend dependency rules

```mermaid
flowchart TD
    Main[main.py and API dependencies] --> Routes[HTTP routes and schemas]
    Main --> Adapters[CSV, SQLite, OpenAI adapters]
    Main --> Application[Application use cases and ports]
    Routes --> Application
    Routes --> Domain[Domain models and rules]
    Application --> Domain
    Adapters --> Domain
    Adapters --> Ports[Application port contracts]
```

- **Domain:** no FastAPI, Pydantic, SQLite, OpenAI SDK, filesystem, environment, or network access. Plain functions, dataclasses, typed structures, and errors express financial and matching rules. Use specific modules such as `domain.review`, rather than a growing miscellaneous `models.py` or `utils.py`.
- **Application:** defines operations such as save review batch and categorize upload. Depends on domain rules and small typed I/O contracts in `application/ports.py`. It receives collaborators rather than creating connections or SDK clients. It does not import concrete adapters or HTTP schemas. Add protocols only for actual I/O boundaries required by these operations; do not create generic CRUD interfaces or a base repository hierarchy.
- **Adapters:** implement those contracts and translate external data into application/domain values. SQL belongs in SQLite adapters; provider request construction belongs in the OpenAI adapter. Adapters may depend on port definitions, but not application service implementations or routes. Third-party SDK types remain inside their adapter.
- **HTTP:** translates requests, responses, and domain errors into status codes. Request models do not become domain objects merely because they are convenient. Routes call application operations; service construction and adapter wiring belong in `api/dependencies.py` and `main.py`.
- **Assembly:** `main.py` exposes `app`, includes routers, wires startup/shutdown, and serves web assets. Preserve `uvicorn app.main:app`; derive static paths from the project root rather than a relocated route module's parent directory. Injected collaborators must have explicit lifetimes and close their resources.

Keep Python package initializers free of database, network, or environment-loading side effects. Load configuration explicitly at assembly/startup so importing a domain module does not initialize the application. Environment-based provider selection and price overrides belong in configuration/adapters; pure cost arithmetic can remain in the domain.

Transaction boundaries belong to an entire operation. A batch-write port must save decisions, revisions, and audit history atomically; separate adapters must not each commit pieces of one save. SQLite owns the concrete transaction mechanism. No database transaction spans a provider request. Sharing a connection is an explicit operation-scoped choice, not a global mutable singleton.

Do not duplicate precedence logic between adapters, HTTP endpoints, or clients. The same domain resolver and application operations must serve categorization, recategorization, and review. Preserve legacy endpoints as translators to those operations until their retirement is explicitly approved.

## Frontend dependency rules

- `App.tsx` composes screens and providers. Feature panels own their user interactions; generic UI primitives have no knowledge of review groups, uploads, or financial rules.
- Each feature owns its request functions, state transitions, and components. Generic HTTP/error/download handling stays in `src/api/client.ts`. Existing upload modes remain one feature unless they develop separate responsibilities.
- Extract the review draft reducer/helpers before splitting the table into many components. Preserve draft identity, hidden selections, server revisions, and conflict recovery throughout the extraction. Add a hook only when coordinating React state or effects requires one.
- Cross-feature imports use an intentional public module such as `features/review/api.ts`, not another feature's private component or draft implementation. Add a small public export file only when it makes this boundary clearer; avoid blanket re-exports.
- The backend owns financial definitions, authoritative matching, and persistence. Frontend category validation is user feedback; the backend still validates every save. Taxonomy choices come from the backend, not a second independently maintained list.
- Keep existing test runners and the `@/` source alias. Unit tests under `frontend/tests/` may mirror feature paths when the test command is updated to discover them; do not relocate tests silently or add a runner just for this layout.

## Tests and enforcement

| Boundary | Verification |
| --- | --- |
| Domain | Table-driven tests for exact matching, precedence, reviewed Unknown, normalization, and amounts; no database or network. |
| Application | Fake storage/provider collaborators verify orchestration, failure behavior, and prohibited AI calls. |
| SQLite | Disposable databases verify atomic saves, revision conflicts, Undo, persistence, and migration recovery. |
| HTTP | Real application services and disposable SQLite verify status codes and response shapes; external AI is stubbed. |
| Frontend | Existing pure TypeScript tests and mocked Playwright workflows verify drafts, filters, saves, and uploads. |
| Complete stack | Add a separate real-API Playwright configuration when a cross-stack change requires it. Use a disposable database and stub provider; existing mocked workflows remain fast UI checks. |

When the backend boundaries are implemented, add focused import-boundary checks using Python's standard AST tools: domain must not import application/API/adapters or external I/O frameworks; application must not import API/concrete adapters; adapters must not import routes or service implementations. These enforce module dependencies, rather than asserting exact filenames or requiring a new architecture-testing dependency. Include them in `make check-backend`.

Keep `make setup` and `make check` as the public command interface. Mypy continues to cover all of `app/`; Ruff continues to cover `app/` and `tests/`. When splitting backend tests into subpackages, include package markers and update unittest discovery if needed so every existing test still runs. Changes to frontend test discovery, static paths, aliases, or API mocks require their corresponding configuration updates in the same change.

## Later additions and their triggers

These paths are reserved design guidance, not empty scaffolding to add now.

| Capability | Placement and trigger |
| --- | --- |
| Versioned schema migrations | Implemented in `app/migrations/` with separate cache/review/ledger/tags histories and atomic ordered SQL execution. Keep this current path until an adapter refactor is approved; `app/adapters/sqlite/migrations/` remains its possible later destination. SQL migration files are source; SQLite databases and backups are not. |
| Permanent ledger and accounts | The approved schema and connection foundation is in `app/ledger.py` and `app/migrations/ledger_001.sql`. Atomic backend ingestion is implemented in `app/import_service.py` and `app/import_rules.py`; the additive ledger HTTP API and frontend import/history/retry workflow are implemented. Keep current paths until a refactor is approved; feature modules under the proposed layers remain possible destinations. Keep provenance and duplicate detection separate from tag suggestions. |
| Recurring tracking and insights | Domain/application feature modules plus read queries in SQLite and web feature folders. Expected payments remain distinct from posted transactions. Add only when their requirements are approved. |
| Mobile | A normal root `mobile/` directory when client development begins. It calls the backend API, never the Python package or live SQLite file. Framework and build tooling are a separate decision. |
| Shared client contract | Backend HTTP schemas remain the source. When adopting generation, record a generated `contracts/openapi.json` and produce TypeScript transport types/client from it, with a deterministic regeneration check. A real web/mobile consumer justifies `packages/api-client/` and workspace tooling; until then keep the web client under `frontend/`. Never hand-edit generated output or share backend domain classes as transport schemas. |
| Durable jobs | A worker entry point reusing application operations and a persisted job adapter, when the architecture's timeout/recovery triggers are met. Do not put job logic inside HTTP handlers. |
| Deployment | Add `deploy/` for actual hosting/container configuration when a deployment target is selected. Keep secrets external and runtime data outside application images. |

Avoid adding `backend/`, `apps/`, a root npm workspace, a shared UI package, or multiple Python projects just to mirror a future scale. Reconsider these paths when there is a concrete build, ownership, or release requirement; record the decision before moving tooling roots.

## Incremental implementation order

1. **Capture the baseline.** Review the current uncommitted foundation changes separately. Confirm all checks pass. Record the existing routes, response shapes, CSV behavior, resolver precedence, and representative synthetic conflict/Undo behavior before moving code.
2. **Extract domain rules.** Move pure taxonomy and context/resolution functions into `domain/`, keeping temporary re-exports only where existing callers require them. Leave database schema and data untouched. Run backend checks and boundary tests for the extracted modules.
3. **Extract adapters and use cases.** Introduce the smallest I/O contracts, move existing SQLite/CSV/provider code, and extract review and categorization operations. Preserve transaction boundaries, provider payloads, error mapping, and dependency injection in tests. The separately approved migration foundation now owns schema DDL in `app/migrations/`; preserve its history, checksums, and transaction boundaries during extraction.
4. **Thin the HTTP layer.** Move routes and transport schemas into `api/`; keep `main.py` as assembly. Update imports, test patch targets, asset paths, and API contract checks in the same change. Keep URLs, response fields, and successful/error behavior compatible.
5. **Organize web features.** Move API mechanics and feature files, extract draft transitions, then separate UI responsibilities as needed. Update aliases/imports, unit-test discovery, and Playwright selectors only when necessary; preserve accessible interactions.
6. **Finalize test organization and documentation.** Move tests only after the relevant boundary is extracted. Keep all existing tests, remove temporary compatibility re-exports after callers migrate, and update README commands and AGENTS guidance to describe the implemented layout. Run `make check` and affected real-API integration checks.

Each step is a separate reviewable change. Do not combine file moves with ledger implementation, new matching semantics, dependency upgrades, schema changes, or real-data operations. Before continuing feature work, approve the intended boundaries and the next refactor step explicitly. The existing application remains the baseline until that step is implemented and verified.
