# Product and architecture agreement

## Scope and status

Start with a single-user expense tracker. Keep **FastAPI, React, and SQLite**. Imported transactions and tag memory are stored permanently in SQLite, rather than requiring the user to re-upload CSVs to access their history. Support growth beyond 10,000 transactions through indexed queries and pagination; this row count alone does not justify PostgreSQL or Redis.

Multi-user access and a mobile client are later capabilities. Preserve clear ownership and API boundaries now, without requiring a hosted identity system, a backend rewrite, or new infrastructure for the first version. Manual transactions, recurring tracking, and insights build on the same stored ledger as CSV imports. Expected recurring payments remain separate from actual posted transactions.

This agreement governs the next implementation. The ledger, tag memory, classification/retry, dashboard, own-account transfers, combined review, and per-transaction names are implemented alongside the legacy category-memory flow; see [code-map.md](code-map.md) for the current modules and migrations and the [README](../README.md) for behavior. Real-data migrations remain separately approved operations.

The [repository structure proposal](repository-structure.md) describes code placement, dependency boundaries, future extension points, and a staged refactor. It preserves the existing `app/` and `frontend/` roots. The proposed tree is not the current layout; file moves and schema changes require their own implementation scope and approval.

## System boundaries

Per-transaction display names (`ledger_004.sql`, `app/transaction_names.py`) affect presentation and Dashboard search only. The original `NAMEN` stays authoritative for matching, review grouping, fingerprints, and AI classification, and a name edit has its own revision so stale renames cannot overwrite newer ones. The Edit transaction popup saves name, category and transfer marker atomically (`app/transaction_edit.py`), reusing the Review group save for categories; matching semantics are unchanged.

Manual entries (`ledger_005.sql`, `app/manual_transactions.py`) are ordinary transactions with `source='manual'`; earlier rows are `imported`. A category chosen while adding one is the usual reusable exact-context decision. Imports never link a CSV row to a manual entry, so an identical payment in a later export is saved alongside it and the user deletes whichever is unwanted. Any transaction can be deleted, permanently (`app/transaction_deletion.py`): the row, its tags, overrides, import-row links, review changes and transfer history are removed in one atomic step, so an Undo of a batch that included it skips it. Reusable memory (confirmed rules, legacy mappings, AI suggestions) is keyed by context, not transaction, and stays. A deleted imported transaction leaves a tombstone in `deleted_transactions` holding only its import fingerprint, which makes later overlapping imports leave that row out; manual entries leave none. The fingerprint is a one-way hash of the original fields, so low-entropy values could in principle be guessed from it. `deleted_at` is no longer written; rows hidden by earlier versions stay hidden. Restoring a deleted transaction is not implemented. Editing financial fields and restoring a deleted entry are not implemented.

```mermaid
flowchart LR
    Web[React web client] --> API[FastAPI backend]
    Mobile[Future mobile client] -.-> API
    API --> DB[(SQLite: transactions and tag memory)]
    API -->|NAMEN and category guidance only| AI[AI provider]
```

- **Backend:** owns CSV parsing, input validation, duplicate detection, ledger writes, taxonomy management, category resolution, AI calls, review decisions, and insight calculations. Route handlers delegate to application services; domain logic remains independent of HTTP and UI code.
- **Web client:** uploads files, browses stored history, edits taxonomies, reviews suggestions, and displays insights. Keeps unsaved edits locally and preserves them on failed saves; server confirmation determines whether a change was saved.
- **Future mobile client:** uses the same backend operations and financial definitions. Shares generated API types and appropriate design conventions with web, while using native UI components. It does not access SQLite directly.
- **Persistence:** one local SQLite database with separate tables for the ledger, import provenance, taxonomies, confirmed decisions, and AI suggestions. Database access stays behind persistence functions. Retain the current repository layout until a concrete change requires reorganization.

## Domain concepts and authority

| Concept | Meaning and data rule |
| --- | --- |
| **Transaction** | A financial event with stable ID, account (`RAČUN`), transaction date (`DATUM VALUTE`), direction, exact amount/currency, original description and counterparty. The stored ledger is authoritative for application history and insights. A category does not determine whether money is incoming or outgoing. An explicit own-account transfer marker excludes the transaction from income/expense aggregates without altering its direction or amount. |
| **Import** | A source-file ingestion record with account, content hash, parser version, status, row references, and links to transactions. The approved initial ledger omits filenames and source-file contents. Preserve provenance across overlapping exports; one transaction may appear in several imports. |
| **Taxonomy** | The user's allowed categories, definitions, and examples, with stable category IDs and a revision/fingerprint. Authoritative user configuration; renaming a category preserves references. Category colors are presentation stored outside the fingerprint. Deleting a category clears human decisions that pointed at it (recorded in `taxonomy_change_log`) and leaves those transactions Unknown. |
| **Suggestion** | An AI-generated category with its description key, taxonomy fingerprint, model, prompt version, and normalization version. Persisted in SQLite as reusable tag cache. Can be regenerated, but regeneration costs money and may produce different results. |
| **Confirmed decision** | A human assignment or reusable rule with explicit matching scope, category ID, review state, revision, and change history. Authoritative; never replaced by an AI result or removed by clearing the suggestion cache. |
| **Derived data** | Effective automatic tags, review counts, normalized keys, charts, aggregates, and exported CSVs. Recomputable from stored transactions, taxonomies, applicable decisions, and compatible suggestions. Preserve assignment provenance and enough version information to explain results. |

Financial amounts use integer minor units with currency and supported precision, parsed using Python decimal arithmetic. Reject unsupported precision rather than rounding silently. API amounts are decimal strings, never floating-point ledger values. Transaction dates and separately retained optional booking dates are dates; system events use timezone-aware timestamps.

Do not infer full transactions from the existing review metadata: re-import original CSVs to obtain missing dates, amounts, and bank references. Preserve existing confirmed mappings, AI provenance, exact-group scope, and backups during schema migration.

## Import and categorization rules

1. Validate the complete CSV before committing new ledger entries. Preserve original Slovenian text and convert bank-specific fields into the common transaction model. Imports must not silently drop malformed rows.
2. Recognize identical uploads by account and file hash. Use a reliable bank transaction ID when available for cross-file deduplication. Otherwise automatically match versioned fingerprints of imported transactions one occurrence at a time within owner/account scope, reusing each existing transaction at most once per import and inserting excess incoming occurrences. This treats identical financial keys across exports as the same events, even when they could represent separate legitimate payments. Explicit API choices can preserve separate events. Historical candidates missing a value date still require review because their full key is unknown.
3. Commit new transactions, import links, and completion state atomically. Retrying a completed import must not insert its transactions again. A database transaction must cover duplicate checks and inserts; do not hold it open during AI calls.
4. Resolve categories using a transaction override, then an exact confirmed description/direction/counterparty rule, then an explicitly approved broad description rule, then a compatible AI suggestion, then `Unknown`. New AI calls are made only when requested and needed. Missing counterparty is not a wildcard. Conflicting equally specific rules require review.
5. Keep review state separate from category. A confirmed `Unknown` blocks AI fallback. Save decision batches and audit history atomically with expected revisions; reject conflicting edits and prevent Undo from overwriting newer decisions.
6. An AI failure leaves successfully imported transactions available for review. Classification retries do not repeat ledger insertion. Recategorization is explicit and preserves human decisions; a late AI response must recheck current revisions, taxonomy, and decisions before applying.

The exact-group review rationale is described in [manual-tagging-design.md](manual-tagging-design.md). Its broader matching and alias proposals remain future extensions.

## Ownership, retention, and AI data boundary

Initially all private data belongs to one local owner. Represent that scope explicitly in storage and service calls, including transactions, imports, taxonomies, decisions, and suggestion keys. Financial accounts are distinct from user identities. Later, derive owner scope from authenticated identity and enforce isolation in every query and cross-record reference before enabling multi-user access. Never accept an arbitrary owner ID as authorization.

- Retain transactions, structured import provenance, taxonomies, confirmed decisions, and their history indefinitely until the user explicitly deletes them. No age-based transaction cleanup is permitted.
- Keep reusable AI suggestions in SQLite across restarts. They may be invalidated by taxonomy/classifier changes or explicitly cleared without deleting ledger data or human decisions. Incompatible suggestions must not be silently reused.
- The installable web frontend caches only a public, data-free offline reconnect page. Ledger/API responses, uploaded files and write requests are never persisted or queued by its service worker. Transactions still require the backend; this is not an offline ledger or a separate native mobile client. Worker updates wait for open windows to close.
- Process uploaded CSV bytes transiently and discard them after processing; do not archive original files by default. Persist the structured fields needed to browse history, deduplicate imports, review tags, and export the supported transaction schema without re-upload. Byte-for-byte reconstruction of the original bank file is not promised.
- Keep secrets on the backend and omit transaction text and personal financial fields from logs. Back up authoritative SQLite data using a consistent database backup and verify restores. Before adding scheduled backup rotation or hosted retention, explicitly define backup expiry and how deletion propagates to retained copies.
- AI requests may contain only opaque batch-local IDs, `NAMEN`, and category names/definitions/examples. Amounts, dates, account identifiers, counterparties, owner identity, and other CSV columns are excluded. `NAMEN` itself can contain personal information. Keep provider response storage disabled as in the prototype.

## Architecture decisions

### ADR 001 — Keep FastAPI and React

- **Context:** The existing parser, categorizer, review workflow, and tests already use Python/FastAPI and React.
- **Decision:** Extend these components and separate backend domain services from HTTP handlers as needed. Use FastAPI's OpenAPI contract to generate client types when useful.
- **Alternatives:** Rewrite the backend in Express/TypeScript; reorganize immediately into a new monorepo.
- **Consequences:** Preserve working behavior and avoid a language migration; maintain Python and TypeScript toolchains.
- **Reconsideration trigger:** A demonstrated maintenance or integration requirement that outweighs the cost of porting and revalidating the backend.

### ADR 002 — SQLite is the permanent ledger and tag store

- **Context:** Single-user operation with 10,000+ expected transactions and mostly short writes. The database must retain both financial history and tag memory.
- **Decision:** Use one SQLite database with versioned migrations, foreign keys, short transactions, WAL mode, bounded busy waits, and indexes for account/date, category/date, import identity, and rule/suggestion keys. Paginate history and compute aggregates in SQL. Keep the database on the backend host's persistent local disk; do not share the live file across servers.
- **Alternatives:** PostgreSQL now; separate databases for transactions and tag memory.
- **Consequences:** Simple deployment and atomic changes across ledger and decisions, with one writer at a time. Backups must include durable human decisions as well as transactions. SQL and migration changes will still be needed if the engine changes.
- **Reconsideration trigger:** Repeated lock contention or unacceptable write latency after query/transaction tuning; multiple backend hosts needing shared writes; or operational requirements for managed failover/recovery. Multi-user access prompts a concurrency review, not an automatic migration. PostgreSQL becomes the candidate main database; row count alone is not the trigger.

### ADR 003 — Persist tag memory in SQLite; defer Redis

- **Context:** Repeated descriptions should avoid repeated AI charges, but human corrections must survive cache maintenance.
- **Decision:** Separate durable confirmed decisions from regenerable, versioned AI suggestion tables in SQLite. Deduplicate descriptions before AI calls. Use indexed lookups before adding another cache.
- **Alternatives:** Redis now; memory-only cache; one combined table for human and AI tags.
- **Consequences:** Cache reuse survives restarts without a new service. Any later Redis layer remains disposable and does not become the only store of human decisions or financial history.
- **Reconsideration trigger:** Measurements show repeated lookups or aggregates remain a bottleneck after indexing, or multiple backend instances require shared expiring state such as rate limits or request coordination. PostgreSQL adoption does not itself require Redis.

### ADR 004 — Defer background workers

- **Context:** Imports and AI requests can be slow, but the current scale does not establish a need for a job service.
- **Decision:** Begin with bounded request-driven processing, keeping blocking work off the asynchronous event loop. Persist ledger data before external classification and make failures safely retryable. Do not treat in-process fire-and-forget tasks as durable jobs.
- **Alternatives:** A separate worker and queue from the start; process everything in one long database transaction.
- **Consequences:** Fewer moving parts; request timeouts and manual retries remain constraints. Domain services must remain callable outside HTTP handlers.
- **Reconsideration trigger:** Representative imports exceed request/proxy timeouts, processing must survive request disconnects/restarts, recurring work must run unattended, or interactive latency suffers. Then add durable job records and a worker with idempotent steps, bounded retries, and recoverable claims; neither Redis nor PostgreSQL is automatically required.

## Measurement and approval checkpoint

Before adding infrastructure, measure paginated history, filtered insights, tag lookup, and overlapping imports using synthetic datasets of at least 10,000 and 100,000 transactions. Record query/request latency, lock waits, errors, and import duration on the intended host. Set acceptable latency targets before evaluating results. Tune indexes, pagination, and transaction duration before attributing a problem to database size. SQLite's [deployment guidance](https://www.sqlite.org/whentouse.html) identifies write concurrency and multi-server deployment as key reasons to consider a client/server database.

**Checkpoint:** approve these system boundaries, authority rules, ownership, retention, and AI payload limits before an agent reorganizes the application or migrates its storage. These are documentation decisions; implementation and repository restructuring are separate work.
