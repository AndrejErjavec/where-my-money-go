# Transaction Categorizer

Contributors and agents: start with [AGENTS.md](AGENTS.md) and the [code map](docs/code-map.md) for modules, routes, migrations, and tests.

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

For a container build, persistent-volume configuration, push-triggered image CI and the production database migration plan, see [Docker deployment](docs/deployment.md). Quick start: `docker compose up -d --build`, then open <http://127.0.0.1:8000>. This creates an isolated named database volume; it does not copy your local database. Existing-data migration requires the backup/restore and approval steps in that guide.

The frontend uses React, TypeScript, Vite, Tailwind CSS v4, Base UI/shadcn primitives, and Phosphor icons. Its appearance follows `docs/design/design.md`, with locally served Inter/Manrope fonts extracted unchanged from the licensed reference HTML. Use Node.js 24 and Python 3.14, matching CI. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) version 0.13.1 (for example, `pipx install uv==0.13.1`). GNU Make is used for shared local/CI commands.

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

Open <http://127.0.0.1:8000> and use **Import transactions** to save a CSV to the ledger. Turn off **Use AI for descriptions without a saved tag** for a cache-only import with no AI calls. The dashboard opens on **Import**. Use the sidebar to switch to **Review** for saved transaction groups, category decisions and own-account transfer markers, **History** for filtered, paginated ledger history, or **Dashboard** for income/expense totals and category bands. The interface follows [the design specification](docs/design/design.md): an indigo sidebar, violet actions, neutral cards, category bands, and separate direction/category/review-state chips. Use **Toggle Sidebar** in the header to collapse it on desktop or open its slide-out panel on narrow screens. Selecting a page closes the mobile panel; Escape also closes it and returns focus to the trigger. The header’s **Theme** selector offers Light, Dark, or System (the default); your preference is saved in this browser. Switching views preserves selected files, duplicate choices, review drafts and history filters during the page session. Review updates reusable category memory and saved ledger assignments together; CSV is used only during upload. FastAPI serves `frontend/dist/index.html` and the generated `/assets` files. Rebuild after frontend changes.

For frontend development, keep FastAPI running on port 8000 and start Vite in a second terminal:

```bash
cd frontend
npm run dev
```

Open the URL printed by Vite (normally <http://localhost:5173>). Vite proxies `/api` and `/health` to FastAPI; no CORS configuration is needed. The Vite development server works without a production build.

The original component preset is recorded in `frontend/components.json`; customized design tokens and responsive styling live in `frontend/src/index.css`. Font files and their original SIL Open Font License notices live in `frontend/src/assets/fonts/`. Application dropdowns use the shadcn Base UI Select through `SelectField`, with labelled triggers, keyboard navigation and consistent popup styling. Add matching components with `npx shadcn@latest add <component>` from `frontend/`.

## Install as a PWA

Build the frontend with `npm --prefix frontend run build`, then serve it through the normal FastAPI app (or equivalent hosting that serves the built files). Open it using **HTTPS**, or `http://localhost` / `http://127.0.0.1` on the same device. Supporting browsers can install it through their Install app menu; on iPhone/iPad use Safari's Share → Add to Home Screen. Plain HTTP on a LAN IP does not provide the secure context needed for the service worker. Browser/platform installation requirements are described in [MDN's installability guide](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

The installed app launches in a standalone window with the existing four-square brand icon and the same backend, navigation and decisions. Production HTML links the manifest, favicon and Apple touch icon. FastAPI serves `/manifest.webmanifest`, `/sw.js`, `/offline.html` and the fixed public `/icons/*` files with appropriate content types and revalidation headers. No dependencies, database changes or additional services are needed.

Offline support is deliberately limited to a public reconnect screen. The worker caches **only `/offline.html`**, never app pages, transactions, API responses, uploads, credentials or write requests. It never queues/replays edits or AI calls. Viewing and changing transactions requires a reachable backend; losing connectivity in an already open app continues to use the existing error/draft-retention behavior. On a later offline navigation, the reconnect screen offers **Try again**.

New workers wait until existing app tabs/windows close; they never force a reload or discard open drafts. The normal service-worker lifecycle handles activation, as explained in [the lifecycle documentation](https://web.dev/articles/service-worker-lifecycle). The worker only removes its own obsolete `transaction-categorizer-offline-*` caches. Bump its explicit cache version when changing the reconnect page. Rebuilding and serving the new files is enough for app updates; manifest/worker changes must be served from the same origin and root scope.

Vite development sessions do not register the worker, so offline behavior does not interfere with HMR. `make check-browser` runs both the ordinary mocked workflows on port 5175 and PWA tests against an owned production build/preview on port 5177. PWA tests cover browser installability checks, icon dimensions, offline/reconnect, exclusion of API data from Cache Storage, unrelated-cache preservation and waiting updates; they make no live AI calls. Native installation has not been tested on physical iOS/Android devices.

## Adding transactions by hand

**Add transaction** in the header records a payment that has no CSV line. Account, value date, type (income or expense), a positive EUR amount and a description are required; counterparty, category and **Between my own accounts** are optional. Choosing a category saves the same reusable decision as Review, so it also applies to saved and future transactions with the same description, type and counterparty; the form shows how many are affected first. Without a category, saved decisions and cached suggestions apply. Adding a transaction makes no AI call. The unfinished form stays in memory when closed.

Manual entries carry a **Manual** badge, and the **Source** filter on transaction lists and Review shows all, imported or manual ones. On the Dashboard it filters the transaction list, not the totals. Importing a CSV always saves its rows, even when you already typed in the same payment, so both appear and both count until you delete one. **Actions → Delete** is available for every transaction and is permanent: it removes the transaction and its own review and transfer history in one step and cannot be undone in the app. Category memory (confirmed rules and the AI suggestion cache) is kept. Deleting an imported transaction leaves a data-free tombstone (only its one-way import fingerprint), so importing a later overlapping CSV leaves that row out (reported as "Left out N you deleted earlier") instead of adding it back; a duplicate you explicitly choose to save as new is still saved. A pending `POS terminal` row deleted before its executed version is imported is not recognized, because the fingerprint changes when the bank replaces the counterparty. Manual entries cannot be edited yet beyond the usual name, category and transfer changes.

The `ledger_005.sql` migration adds `transactions.source` (existing rows become `imported`) and `transactions.deleted_at` (no longer written; rows hidden by an earlier version stay hidden). `ledger_006.sql` adds the `deleted_transactions` tombstone table. It is applied when the application starts, so back up a real database and verify the restore first; an older version of the application cannot open the upgraded database.

`POST /api/ledger/transactions/preview` takes `{namen, direction, counterparty}` and returns `{count, category, revision}`. `POST /api/ledger/transactions` takes a 32-character hex `id` chosen by the client, `account_id`, `date`, `direction`, a decimal-string `amount`, `namen`, optional `counterparty`, `category_id` and `is_internal_transfer`, plus `context_revision` from the preview when a category is set. It returns the transaction with 201, or 200 for a repeated identical request; a stale preview or reused ID returns 409. `DELETE /api/ledger/transactions/{id}` permanently deletes any transaction: 204, or 404 for an unknown ID (including a repeated request). Upload responses add `imported.skipped_deleted_count`, the rows left out because of tombstones; `reused_count` excludes them. Transaction responses include `source`, and `source` is an optional query parameter on `/transactions`, `/dashboard`, `/review/groups` and group members.

## Returns

When money comes back for a purchase, open **Actions → Returns** on that expense. Either link the **incoming transaction** that carried the money back, or **type an amount** (cash, or a line you have not imported). Partial returns add up; together they can never exceed the purchase.

You can also start from the money that came back: **Actions → Refund for…** on an incoming transaction lists purchases that still have an open amount. It saves the same link, so the result is identical and either side can remove it. A fully used refund leaves the Dashboard list; find it in History.

- The purchase counts as its amount minus the returns. Lists show that reduced amount with a **Partial return** note; sorting by amount uses it too.
- A fully returned purchase counts nowhere. The Dashboard moves it out of **Matching transactions** into **Fully returned**; History still lists it.
- A linked incoming transaction counts that much less as income, so the money is not counted twice. One incoming transaction can cover several purchases up to its amount. A typed amount changes only the purchase, so if the money is later imported, remove the typed return and link the transaction instead.
- The reduction applies to the purchase’s date, not the date the money arrived.
- Original amounts, categories and transfer markers are unchanged. **Remove** reverses a return. Deleting either transaction removes the returns that involve it.

`GET|POST /api/ledger/transactions/{id}/returns` reads or adds returns (`amount` as a decimal string, `return_transaction_id` or null, `expected_revision`); `DELETE .../returns/{return_id}?expected_revision=N` removes one, and `GET .../return-candidates` (`search`, `limit`, `offset`) lists incoming money still available. From the incoming side, `GET .../refunds` and `GET .../refund-targets` list the linked and the available purchases; saving and removing use the purchase's routes above. A stale revision returns 409. Transaction responses add `returned_amount`, `net_amount` and `returns_revision`; `amount` is unchanged. Dashboard responses add `returned_count` and accept `returned_only=true` to list the fully returned purchases; totals and category counts exclude returned money.

The additive `ledger_007.sql` migration adds `transaction_returns` and `transactions.returns_revision`. Back up the database before first running this version: an older version refuses to open a migrated database.

## Editing categories

The **Categories** page has a searchable list on the left (color dot, name, transaction count, and *new*/*edited*/*deleting* markers; sort A–Z or by most transactions; press `/` to search, arrow keys to move) and an editor for the selected category on the right. On narrow screens the list and editor take turns. Drafts for every category are kept while you switch between them, and a sticky bar shows the unsaved-change count. The page renames, adds, recolors and deletes categories. One **Save categories** is a single atomic revision with an expected-revision check; a stale save is rejected and your edits stay on screen.

- **Rename** keeps the category's stable identity, so saved decisions, Review history and Undo follow it. Legacy rules are pinned to their category identity before names change.
- **Colors** are stored per category outside the taxonomy, so recoloring creates no revision and never invalidates AI tags. Existing categories keep the colors the dashboard chart used where they were unique; collisions and new categories get distinct colors automatically. One color is used for the category everywhere (chart, transaction rows, pickers). Colors are never sent to the AI.
- **Add / description changes** make cached AI suggestions stale by design. Saving copies the suggestions of categories whose description and examples did not change to the new revision (no AI call), so existing tags stay. Suggestions for a category whose description or examples changed are not copied.
- **Delete** (not allowed for `Unknown`) makes the category's transactions Unknown and clears the saved decisions that pointed at it; the cleared decisions are recorded in `taxonomy_change_log` for recovery. Confirm the checkbox before saving.
- **Re-tagging** is a separate, explicit step after saving. It defaults to *All transactions* without a saved decision of yours (re-asking AI suggestions copied forward); *Only transactions without a category* is cheaper. It sends only descriptions and category names, is bounded to 4 batches per click (continue to finish), shows a cost preview in transactions, descriptions and AI calls, and never changes a saved human decision or a confirmed Unknown. Saving alone never calls the AI.

## Persistent category memory

The application stores category memory in `data/category_cache.sqlite3` by default:

- Exact descriptions are deduplicated before an API request.
- AI results are reused only when the complete taxonomy, definitions, and examples match.
- Human-confirmed mappings take priority over AI results and remain valid across taxonomy changes when their category still exists.
- Matching ignores case, Unicode presentation differences, and repeated whitespace.

The **Review transaction tags** table groups saved ledger transactions by normalized NAMEN + direction + counterparty. It does not read CSV observations or require a file selection. Counts refer to distinct saved transactions, including when several imports link to one transaction. Missing counterparties are their own context, not wildcards.

Review starts on **Needs review**; **All transactions** includes resolved groups and legitimate mixed categories or transfer status. Search, type, tag, account and inclusive value-date filters find groups. Search also finds groups containing a matching custom transaction name. The shared sort control offers newest/oldest member dates and highest/lowest signed member amounts, while the default remains the existing largest-groups ordering. Sorting and searching do not change group membership or save scope. Account/date filters find groups containing a matching transaction; edits still apply to the full displayed group count, including transactions outside those filters. Groups are paginated, 50 per page. Expand **Details and transactions** for saved dates, decimal amounts, account and counterparty, with 25 transactions per detail page.

Choose a category or **Between my own accounts** for a group, select groups for bulk changes, or mark individual transfers in the details. Category choices save exact reusable rules in tag memory and immediately refresh matching ledger tags without AI; they apply to future matching imports as well. Existing transaction-specific category overrides retain precedence. Transfer choices are independent: they mark the explicitly previewed saved transactions and do not create future transfer rules or infer status from a category name. **Leave Unknown / reviewed** confirms an ambiguous category and blocks AI fallback. **Skip for now** temporarily hides a group from the review queue.

Edits remain drafts across filters, pagination, navigation and failed saves. **Save changes** shows affected groups and transactions and commits rules, effective tags, transfer changes and history atomically. Stale scope/revision conflicts reject the complete batch; drafts are retained. **Undo last save** restores the previous decisions unless newer decisions would be overwritten. After saving or Undo, View and Dashboard refresh from stored state. No CSV references, CSV confirmation uploads or separate transfer-review panel appear in Review.

Legacy CSV categorization, reviewed-category confirmation and cache-only recategorization APIs remain available for existing clients. Their observations, confirmed mappings and Undo history are preserved. They do not supply the current web Review table and cannot reconstruct missing ledger events. Changes made through legacy APIs still require explicit saved-tag resolution for ledger snapshots.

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

## Structured import parser

`app.csv_service.parse_transactions` parses bank exports into immutable transaction values used by ledger ingestion and the additive HTTP API. Legacy CSV upload/download API behavior remains in place.

- Requires `RAČUN`, `DATUM VALUTE`, `DOBRO`, `BREME`, and non-empty `NAMEN`. `RAČUN` is normalized by removing whitespace and uppercasing. Header matching ignores case and surrounding whitespace; duplicate or empty headers are rejected.
- Uses `DATUM VALUTE` as the transaction date, accepting `D.M.YYYY` (including padded days/months) or `YYYY-MM-DD`, with calendar validation. `DATUM KNJIŽENJA` is optional, separately preserved booking metadata.
- Supports EUR with up to two decimal places. `VALUTA` supplies the currency when present; an absent column uses the explicit EUR default, while an empty value or unsupported currency is rejected.
- Parses decimal-comma amounts (including grouped thousands) and decimal-point amounts using `Decimal`, then converts exactly to signed integer cents within SQLite's 64-bit range. Excess precision is rejected, including trailing digits such as `1,230`. Dot-only `1.234` is treated as a decimal amount and rejected for excess precision, rather than guessed to mean thousands.
- Derives income/expense from the populated `DOBRO`/`BREME` column, except that a [negative `BREME` amount](#negative-breme-amounts) is income with a positive amount. A sign in `DOBRO` is preserved, and the original amount text is always kept.
- Preserves original `NAMEN` and counterparty text. Counterparty comes from `UDELEŽENEC - NAZIV`, with `recipient` as a fallback; missing counterparties are `None`.
- Accepts the explicitly observed header variants `RA»UN`, `DATUM KNJIéENJA` and `UDELEéENEC - NAZIV`. This applies only to header lookup; transaction text is never repaired. Alias collisions are rejected.
- Accepts omitted trailing optional cells as empty, matching bank exports that omit their final separators. Rows must still include cells through the last required column (`RAČUN`, `DATUM VALUTE`, `DOBRO`, `BREME`, `NAMEN`, and `VALUTA` when present). Interior empty cells still require separators; values are never shifted between columns.
- Returns all transactions only after complete validation. Empty uploads, malformed quoting, blank transaction records, missing required cells, and extra columns are rejected. Row references identify the starting physical CSV line, including for quoted multiline fields.

No categories are inferred, files retained, database operations performed, or provider calls made by this parser. Upload size limits remain enforced by the existing HTTP boundary.

## Ledger storage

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

## Atomic CSV ingestion

`app.import_service.import_csv` accepts CSV bytes, a `LedgerStore`, and explicit trusted `owner_id`/`account_id` scope. It validates the complete upload (including the 10 MB bound), prepares matching keys and fingerprints, then delegates one atomic write to the SQLite adapter. It makes no AI calls and does not save tags. Legacy CSV HTTP endpoints are unchanged; `/api/ledger/imports` uses this ingestion operation.

- All rows must contain the same bank account identifier, matching the selected account. An unbound account is bound atomically on the first completed import; failed validation or overlap preview does not bind it.
- An identical account/file hash returns the existing completed import with `already_imported=True` and zero inserts, including after a process restart. Subsequent duplicate choices do not modify a completed import.
- A version-2 financial fingerprint includes transaction date (`DATUM VALUTE`), direction, exact signed cents, currency, normalized NAMEN and normalized counterparty. Normalization uses the existing NFKC/case-folding/whitespace behavior; no fuzzy matching or number stripping is added. Each identical occurrence within the incoming file has a separate occurrence index.
- Matching financial fingerprints in the same owner/account scope are deduplicated automatically, one occurrence at a time. Each existing transaction can be reused once per import; additional incoming occurrences create separate transactions. A first export containing repeated identical rows preserves every occurrence. Across exports, separate legitimate events with identical keys are treated as the same events; API callers can explicitly choose a new event when needed.
- Historical candidates missing a value date still require review because their complete key is unknown. Such overlap returns `status="needs_review"`, row references and candidate IDs with no import or transaction writes. The entire file waits for review, including its unambiguous rows. No pending CSV bytes or transaction payloads are retained; the caller must keep or re-submit the same file and any partial choices for the reviewed retry. The import UI now retains the file and offers explicit per-row link/new choices before resubmitting it.
- `decisions` maps a physical row number to an existing candidate ID, or explicitly to `None` to create a distinct transaction. Missing choices use automatic occurrence matching, except for historical candidates missing a value date. Unknown rows, stale/invalid candidate selections, cross-scope references, and reuse of one transaction for multiple rows of the same import are rejected without writes.
- Account lookup, identical-import checks, candidate lookups, reviewed choices, transaction inserts, row links and import completion share one `BEGIN IMMEDIATE` transaction. Candidates are rechecked on every attempt. Concurrent identical uploads insert once; concurrent overlapping files reuse matching transactions without inserting duplicates. Database failures roll back the complete batch and permit a clean retry.

The result contains status, import ID (only when completed), row count, inserted/reused counts, the identical-import flag and unresolved candidate rows. `reused_count` counts linked existing transactions for a new import, or all rows when returning an already-completed import. There are no automatic operation retries. Future async HTTP handlers must offload this blocking operation from the event loop.

## Versioned taxonomy and suggestion storage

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

## Persisted ledger tags without AI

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

Stored assignments are explicit resolution snapshots. Ledger Review saves and Undo re-resolve affected assignments in the same transaction (see below); changes made through legacy APIs become visible only after re-running resolution. Clearing AI suggestions leaves stored assignments, source IDs, classifier metadata and historical taxonomy snapshots intact. Source IDs are explanatory values rather than cascading suggestion foreign keys, so cache maintenance cannot delete assignments or human decisions. Explicit recategorization after clearing may replace an automatic assignment with unresolved `Unknown`.

Tests use synthetic imports and disposable databases, assert no provider construction, and cover precedence, reviewed Unknown, exact context boundaries, category renames, ownership, migration preservation, revision stability and atomic rollback. Applying these migrations to real data remains a separately approved operation.

## AI tagging from Review

**Try AI tagging** tags untagged transactions in the selected groups, or groups on the current page when nothing is selected. It uses saved decisions and compatible suggestions before calling OpenAI, and preserves confirmed decisions, including confirmed Unknown. Valid AI Unknown is already tagged and is not resent. Up to 100 groups and 1,000 untagged transactions are selected per attempt, with at most four non-retried provider requests. If rows remain, use another explicit attempt. No upload is required.

The activity log retains the latest ten attempts in browser memory while Review remains mounted. Each attempt reports success, partial completion or an error, with remaining untagged counts. Expand **OpenAI response and tagging details** for validated returned categories, NAMEN, batch-local IDs, model, response/request IDs when available, safe error type/HTTP status, known token usage and estimated cost. Unvalidated output, raw SDK error messages, request headers and credentials are excluded. Provider response storage remains disabled. Server logs record successful provider batches, failed attempts and operation outcomes without transaction text or raw provider bodies. No live AI calls are made by tests.

Unsaved manual drafts survive tagging and failed requests. A changed tag revision can make an old draft stale; saving then returns a conflict while retaining the draft. Tagging does not confirm suggestions or alter transfer markers. Successful batches remain saved if a later batch fails; retries reuse those checkpoints.

`POST /api/ledger/review/classify` accepts `{taxonomy_version, group_ids, max_batches}` (default four, allowed 1–4). Group IDs must be 1–100 distinct owner-scoped review groups. It returns `{selected_count, pending_count, classification}` with the existing classification fields plus additive `provider_responses`. Group responses also include `untagged_count`. Scope lookup and provider work run off the event loop. Stale taxonomy returns 409, missing groups 404, invalid input 422 and storage errors 503. Provider failures return a 200 result with `classification.status="failed"`; they are never automatically retried. The selection covers each chosen exact group, including members outside current account/date/import filters, matching Review's group edit scope. The normal upload/retry responses also include the additive diagnostics.

## Classification and retry of stored transactions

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

GitHub Actions runs the backend, frontend and browser checks on pushes and pull requests using these same commands. CI installs dependencies from lockfiles and uses placeholder AI credentials with a local-only provider URL. No deployment is performed. After the workflow has run on GitHub, configure branch protection to require **Backend checks** and **Frontend and browser checks**; adding the workflow alone does not block merges.

For an approved dependency change, edit `pyproject.toml` (or use `uv add` / `uv add --dev`), run `uv lock` and `uv sync --locked`, and review both declaration and lockfile changes. Use targeted upgrades such as `uv lock --upgrade-package PACKAGE` deliberately; do not refresh unrelated dependencies. Commit `uv.lock` with Python dependency changes. The previous `requirements.txt` is replaced by this workflow.

Browser tests use synthetic CSVs and mocked API responses, covering review drafts, atomic saves, conflicts, Undo, reviewed-category uploads, sidebar navigation, and mobile layout without changing the local database or making AI calls.

Dashboard income and expense summaries show their six largest categories by exact amount, breaking ties by category name. **Other categories** expands an inline list below the top six with the remaining categories, amounts and counts; selecting one opens its matching transactions. Totals and the category band continue to include every category. Summaries with six or fewer categories have no collapsible section.

## Consistent transaction list controls

Dashboard, History and Review use the same **Search transactions**, **Sort transactions** and **Transaction type** controls. Search matches original descriptions, custom names and counterparties as literal Unicode case-insensitive substrings (maximum 200 characters). Sort by newest/oldest value date or highest/lowest signed amount; date sorting places undated rows last. Search, sort and type changes reset the list to its first page. Search and sort apply on the server before pagination.

Income/expense category pages retain their fixed direction and omit the type selector. Expanded Review group transaction lists also omit it because every member shares the group's direction; they have their own search/sort and preserve staged transfer/category drafts. Review's main group list retains its largest-groups default and offers the same four date/amount sort choices using the newest/oldest date or highest/lowest signed amount among members. Group edits continue to apply to the complete exact group. Duplicate radio choices remain a complete set of matching candidates rather than a separately filtered transaction browser.

Dashboard list controls affect only the transaction list; the overview totals and category bands retain their date/category scope. History keeps its extra date filters and a **Categories** multi-select (any selected category, plus **Untagged** for transactions without a valid tag; none selected means all); Review keeps its category/account/date filters. All filters stay in memory across sidebar navigation, and failed reads keep previous results. No AI calls or financial writes are performed by filtering.

## Ledger JSON API

`app/ledger_api.py` exposes additive routes through `app/main.py`. `app/ledger_service.py` coordinates ingestion and classification; `app/ledger_queries.py` owns read SQL and `app/ledger_models.py` its domain read models. Legacy CSV/review endpoints and their frontend remain compatible. `frontend/src/lib/ledger-api.ts` provides checked transport types and request functions used by the ledger UI under `frontend/src/features/ledger/`.

| Route | Behavior |
| --- | --- |
| `GET /api/ledger/context` | Local accounts, current taxonomy snapshots, default account/taxonomy IDs. Initializes one persistent default taxonomy on first use. |
| `POST /api/ledger/imports` | Multipart `file`, optional `account_id` or `detect_account=true` (uses the account with the file's RAČUN, else the first account without a number, else creates one; the result reports `account_id` and `account_created`), `taxonomy_id`, `classify` (default true), `max_batches` (default 4, range 1–14), `decisions` (JSON array). Returns JSON ingestion result, current status and classification summary. |
| `GET /api/ledger/imports/{id}` | Current computed import coverage under optional `taxonomy_id`; no AI call or tag refresh. |
| `POST /api/ledger/imports/{id}/classify` | JSON `{taxonomy_id?, classify?: true, max_batches?: 4}`. Explicitly retry saved transactions; `classify: false` only refreshes from human decisions/cache. |
| `GET /api/ledger/dashboard` | Filtered income/expense totals, category breakdowns, and paginated transactions in one read snapshot. See the dashboard contract below. |
| `GET /api/ledger/transactions` | Paginated history: `limit` 1–100 (default 50), `offset` 0–1,000,000, optional `account_id`, `import_id`, `taxonomy_id`, ISO `date_from`/`date_to` inclusive, `direction` (`income`/`expense`), `search` (maximum 200 characters), `sort` (`date_desc` default, `date_asc`, `amount_desc`, `amount_asc`), repeated `transaction_id` (at most 100) for scoped duplicate-candidate details, repeated `category_id` (at most 100, each in the taxonomy or 404) and `untagged` (boolean); selected categories and `untagged` match by OR against the current valid tag, and a stale tag counts as untagged. |
| `GET /api/ledger/transactions/{id}/category-context` | Returns `{group, categories, taxonomy_version}` for the saved transaction’s full exact review group, including its count and revision. Owner scope is fixed server-side. Missing/out-of-owner transactions return 404; storage errors return 503. Reads never call AI or refresh tags. Save/Undo use the existing `/review/changes` endpoints. |
| `GET /api/ledger/taxonomy` | Current revision and categories (`id`, `name`, `description`, `examples`, `color`, `transaction_count`). Assigns missing colors on first read. |
| `PUT /api/ledger/taxonomy` | Atomic edit: `{expected_revision, categories:[{id?, name, description, examples, color?}]}`. Omitted existing IDs are deleted; `Unknown` is required. 409 on stale revision, 422 on invalid input. Returns `{taxonomy, changed, added, removed, cleared_decisions}`. No AI call. |
| `GET /api/ledger/taxonomy/retag-preview?scope=all\|unknown` | Candidate transactions, distinct descriptions and estimated AI calls. |
| `POST /api/ledger/taxonomy/retag` | `{taxonomy_version, scope, max_batches≤4}`; explicit bounded AI re-tag, same response shape as `/review/classify`. Human decisions are never changed. |
| `PUT /api/ledger/transactions/{id}/name` | JSON `{display_name: string or null, expected_revision: integer}`; names are trimmed, 1–200 characters on one line. Null restores the original name. Returns `{transaction_id, display_name, name_revision}`. Stale revisions return 409 without writes; unchanged saves keep the revision. Missing/out-of-owner IDs return 404, invalid input 422, storage failure 503. Ownership is fixed server-side. |

The server fixes ownership to the local owner; clients cannot select another owner. This is a local single-user API, not authenticated multi-user access. Database/provider operations run outside the asynchronous event loop. Routes construct `TagStore` against `CACHE_DB_PATH` (default `data/category_cache.sqlite3`); **using these routes on real data initializes the approved migrations and requires separate execution approval, a consistent backup and verified restoration first**. Migrations through `ledger_004` and `tags_005` have been applied to the owner's real database; later migrations still require that approval.

CSV bytes are bounded at 10 MB and validated completely before financial writes. CSV filenames/content are not persisted by this API. New imports return **201**; identical completed uploads return **200**, refresh cache-only and never automatically repeat provider work. Overlapping exports automatically reuse matching occurrences and insert only excess occurrences. Historical candidates missing a value date return **409** with `imported.status: "needs_review"`, candidate transaction IDs and no new import/transaction writes. Resubmit the file with `decisions: [{"row_number": 2, "transaction_id": "candidate-id"}]` to link an existing transaction, or a null transaction ID to explicitly create a separate event. Row numbers include the header. Nothing is persisted for an unresolved preview.

Uploads remain saved when classification fails. A successful HTTP upload response may therefore contain `classification.status: "failed"` or `"partial"`; inspect this field and `status.pending_count`. Explicit retry operates on the saved import ID. It makes at most the requested number of non-retried provider calls and selects at most 1,000 pending transactions; cache-only passes before and after classification cover the entire import in short batches, including repeated descriptions outside that selection. Larger unfinished imports require another explicit retry. Concurrent classification requests can still duplicate provider charges; no worker, durable job, or cross-request provider-call claim is implemented.

Import `status` describes persistence; `classification_status` describes current coverage (`pending`, `partial`, `completed`). Covered `Unknown` can be a valid human or AI decision; `unknown_count` and `reviewed_count` remain separate. GETs never call the provider. Statuses are computed snapshots, not durable job/progress records. Failed-attempt diagnostics and token totals are returned by the POST rather than stored as import history.

History returns `entries`, `total`, `limit`, `offset`, ordered by transaction date descending then ID descending. `amount` is a signed decimal string with exactly two places, preserving any explicit CSV sign; `direction` independently carries income/expense. The frontend does not convert ledger amounts to floating point. Historical rows without a value date retain null `transaction_date` and sort last. Incompatible tag projections (taxonomy/classifier/source changes, higher-priority human decisions, deleted suggestions) are returned as `tag: null`, with `tag_stale: true` when a stored projection exists. Refresh via cache-only classification before reviewing those tags. A page and its count share a read snapshot; offset pages can shift when other requests import transactions.

Missing/out-of-owner records return **404**, invalid CSV/decisions/filters **422**, oversized files **413**, taxonomy/revision conflicts **409**, and unavailable storage **503**. A 503 can occur after ingestion commits; retry the identical file or use a known import ID rather than assuming the import was rolled back. The TypeScript client preserves decimal strings, validates response states, and treats duplicate-review 409 responses as data. Integration tests exercise real HTTP/services with disposable SQLite and a stub AI provider; no live provider calls are required.

## Ledger frontend

The three-dot **Actions** button beside a transaction in View, Dashboard or Insights opens a menu with **Edit**, **Returns** / **Refund for…** and **Delete**. **Edit** opens the **Edit transaction** popup with the name, category and internal-transfer marker; it also has the Returns/Refund and Delete buttons. **Save changes** is disabled until something differs from the saved values, applies every change together (or none of them) and closes the popup; **Cancel** or Escape discards the draft. There is no Undo from this popup. Returns, refunds and Delete open their own dialogs and are unavailable while there are unsaved changes. A custom name applies only to that saved transaction; **Restore original name** followed by Save removes it. The original bank `NAMEN` remains visible beneath a custom name and continues to drive matching, review grouping, duplicate detection and AI requests. Future imports do not inherit custom names. Dashboard search matches both custom names and original descriptions, as well as counterparties. Individual transaction details and duplicate candidates also show the custom name with its original description; review group headings retain the original grouping text.

A category change in the popup applies to the complete exact original-description/direction/counterparty group and future matching imports, including saved transactions outside the current list filters; the popup states how many are affected, and existing transaction-specific overrides retain precedence. The name and transfer marker apply only to the chosen transaction. `PUT /api/ledger/transactions/{id}` saves the changed parts in one database transaction, each checked against its expected revision. Save errors keep the draft, and **Reload saved values** refreshes revisions while retaining your changes. No AI calls are made.

The additive `ledger_004.sql` migration stores nullable `display_name` and an independent `name_revision`, defaulting to null/0 for existing records. Transaction responses include both fields; existing fields and pagination remain compatible. Renaming does not change category/transfer revisions, financial fields or import fingerprints, and makes no AI call. Failed saves retain the draft. A conflict offers **Reload current name**, which fetches the latest name/revision while retaining the typed draft for deliberate resubmission. Escape/Cancel dismiss the dialog; unsaved names remain in memory only until dismissal or page closure. Applying this migration to a real database still requires separate execution approval and a consistent backup with restoration verified on a disposable copy.

The sidebar provides **Dashboard**, **Import**, **Review**, **Categories**, and **History**; the initial page remains Import. Import contains **Import transactions**; View contains **Saved transactions**. Import settings and category definitions come from `/api/ledger/context`. Choose an account, select a CSV (maximum 10 MB), and decide whether uncovered descriptions may use AI. **Import CSV** stores transactions and then classifies; it does not generate a download or add CSV columns. The active ledger taxonomy is edited on the Categories page.

A successful upload shows inserted/linked counts and the latest saved import's tagged, pending, reviewed and Unknown counts. Failed or budget-limited classification leaves these transactions saved. **Continue AI tagging** explicitly retries only the saved import, with at most four provider requests per click. **Apply saved tags** refreshes from human decisions/cache with no AI call; **Check import status** only reads current coverage. Identical files, including renamed copies, show an already-imported message and trigger no automatic AI retry. There is no automatic retry loop.

Overlapping files import automatically using the financial fingerprint and occurrence counts. When historical matching transactions lack a value date, files show **Review possible duplicates** with CSV row numbers and the existing transactions' descriptions, value dates, amounts, directions and counterparties. Choices start unselected; select an existing event or explicitly create a separate event for every conflicting row, then use **Import with these choices**. Ten conflict rows are shown per page; choices survive paging, history filtering and failed saves. Candidate details are fetched through owner-scoped, bounded history queries. If those reads fail, reload matching transactions before linking one. The selected file and choices stay in browser memory until replaced or the page is closed/reloaded; CSV bytes and filenames are not stored in the ledger.

Saved history loads independently, 25 transactions per page, with a category multi-select, inclusive value-date filters and the shared search, sort and transaction-type controls. Dashboard, category results and saved history arrange desktop rows as Value date, Description, Counterparty, Category, Direction, Amount and an ellipsis Actions menu. Narrow screens present these rows as transaction cards. History retains account details below the description, booking dates below the value date and review/provenance details below the category. It shows original descriptions, counterparty, account, decimal amount, booking date when available, tag source and review state. Reads make no AI call. Request results from superseded filters are ignored. Filters/history errors do not erase upload drafts or the latest saved import. Refreshing the page restores history; the latest-import status panel is session-only. To resume classification after a reload, re-upload the same CSV to retrieve its existing import and then choose **Continue AI tagging**. Review saves update matching ledger tags immediately without AI. **Apply saved tags** remains available for explicit cache-only refreshes after changes made outside the current Review workflow.

Verification includes the standard mocked browser workflows and a separate real-API suite:

```bash
# From frontend/, with the locked Python environment and uv available:
npx playwright test --config playwright.ledger.config.ts
```

The separate configuration owns servers on 8006/5176, refuses existing servers, and uses `tests/ledger_browser_server.py`, which creates its own disposable database and injects a synthetic provider. It tests an intentionally failed first classification, persistence, explicit retry, renamed-file idempotency, automatic overlap deduplication, reload and desktop/mobile history. It makes no live AI calls and never uses a configured real database. Vite uses `API_PROXY_TARGET` to point this fixture at its owned backend; the normal development default remains `http://127.0.0.1:8000`. The standard `make check-browser` suite intercepts every ledger request, so it cannot accidentally reach a developer's running backend.


## Negative BREME amounts

The bank exports some incoming money as a negative `BREME` amount. Every CSV import reads such a row as **income** with a positive amount; the amount as written is kept with the transaction. A negative `DOBRO` amount is unchanged.

Transactions imported before this rule are changed only when you run the repair yourself. Without `--apply` it only counts them. With `--apply` it first writes a verified backup beside the database:

```sh
uv run --locked python -m app.negative_breme_repair --database data/category_cache.sqlite3
uv run --locked python -m app.negative_breme_repair --database data/category_cache.sqlite3 --apply
```

A category that came from an expense rule stays on that transaction. Transactions with returns recorded against them are skipped; remove the returns and run it again. Importing an overlapping export is safe before and after the repair.

## Transaction dashboard

Select **Dashboard** in the sidebar to explore the saved ledger. **Last week**, **Last month**, and **Last year** select trailing 7, 30, and 365 calendar days including today in the browser's local time. **All time** removes date bounds. Custom dates use inclusive transaction/value-date bounds; historical transactions without a value date appear only when both bounds are absent.

The **Matching transactions** toolbar provides **Search transactions** and **Sort transactions**. Search matches literal substrings in custom names, original descriptions and counterparties, ignoring Unicode case and surrounding search whitespace. List search combines with the selected dates/category and affects only the transaction list. Date selectors set the scope for both the overview and list. Separate income and expense pie charts show category amounts, ordered largest first in both the slices and category lists (equal amounts use category-name order); click a slice or its category button (also keyboard accessible) to open a transactions-only page scoped to that category, the clicked income/expense direction and selected dates. **Back to dashboard** returns to the overview. Missing/stale tags form **Untagged**, separately from a valid confirmed or AI **Unknown**. Reads do not refresh tags or call the AI provider.

Selecting a Dashboard category or pie slice opens a transactions-only page. URL query parameters (`page=transactions`, `direction`, `category_id` or `untagged=true`, and optional `date_from`/`date_to`) preserve the selected scope across reloads and browser Back/Forward. The list includes only the clicked category and recorded income/expense direction.

Totals exclude transactions explicitly marked as transfers between your own accounts. For other transactions, totals sum absolute amount magnitudes, less any [returns](#returns), by each transaction's stored income/expense direction, regardless of the original CSV sign. This reports directional volume rather than a signed net balance. The transaction list retains original signed decimal amounts. Summaries cover all transactions in the selected dates/category, independently of list search, sorting and pagination; the list shows 25 matching transactions per page. Changing filters resets pagination; filters survive sidebar navigation and request failures. Superseded responses cannot replace newer filter results. **Refresh dashboard** refreshes the overview and list; **Refresh transactions** retries only the list. Sorting offers newest/oldest transaction date or highest/lowest signed amount, and applies to all matches before pagination. The default remains newest first. Undated transactions sort last for both date orders; amount ties use newest date then descending transaction ID, and date ties use descending transaction ID. Changing search or sort resets to page one and preserves the selected dates/category; search, sorting and pagination refresh only the list without refetching or hiding the overview. The controls remain available during loading, failures and empty results. Overview and list requests have independent loading/error states. Each keeps its last loaded content visible during refresh; failures explicitly label retained content as previous results. Superseded responses cannot replace newer selections. Invalid date edits retain the last loaded content and show validation feedback until the range is valid. List search preserves input focus and avoids collapsing the page above the list.

`GET /api/ledger/dashboard` is additive; existing history clients remain compatible. It accepts optional `taxonomy_id`, ISO `date_from`/`date_to`, `search` (maximum 200 characters), `category_id`, `direction` (`income` or `expense`), `untagged` (boolean, default false), `sort` (`date_desc`, `date_asc`, `amount_desc`, `amount_asc`; default `date_desc`), `limit` (1–100, default 25), and `offset` (0–1,000,000, default 0). `category_id` and `untagged=true` are mutually exclusive. The server fixes the owner to `local` and includes all that owner's accounts. The response contains:

- `transactions`: the existing history page shape (`entries`, `total`, `limit`, `offset`), ordered by the selected sort (default descending value-date/ID);
- `income`, `expenses`: nonnegative exact decimal strings with two EUR decimal places;
- `currency`: `EUR`, the ledger's only supported currency;
- `categories`: grouped entries with nullable `category_id` (null for Untagged), `category_name`, `direction`, exact decimal-string `amount`, and transaction `count`.

Within each API response, the page, count and grouped amounts share one SQLite read snapshot. The frontend uses separate requests for overview scope and list filters, retaining the existing API contract; only the list request includes search/sort/pagination and any list-only transaction-type choice. These independent reads can reflect different snapshots during concurrent imports; **Refresh dashboard** refreshes both. Empty matches return zero totals, an empty page and no category groups. Unknown taxonomies/categories return 404; invalid ranges, conflicting filters, unsupported sort values and invalid pagination return 422; storage errors return 503. Totals use an exact SQLite aggregate with Python integer accumulation, including sums beyond SQLite's 64-bit range; no ledger amounts become binary floats. Only chart drawing proportions become JavaScript numbers. No schema migration or new dependency is required.

Dashboard verification is included in `make check-backend`, `make check-frontend`, `make check-browser`, and the real-API Playwright command above. All tests use synthetic data and stubbed/mocked providers.


## Insights

**Insights** shows how your money changes over time, for the last 3, 6 or 12 months or all time (at most 240 months): average monthly spending, net saved and savings rate; monthly income, expenses and net; per-category monthly spending; one month compared with usual; the ten largest merchants; and the five largest single expenses. Selecting a bar, category or merchant opens the matching transactions. It reads saved data only and never calls the AI API.

- Totals follow the dashboard: transfers between your own accounts are left out and [returns](#returns) are subtracted.
- A month is **partial** when it has not ended, or when it is the first or last month with data and more than seven days are missing at its start or end. Partial months are charted but left out of averages, net saved, savings rate and comparisons. A month with no saved transactions counts as a gap, not as zero spending.
- Figures are compared with the previous period only when both periods have the full number of finished months.
- **What changed** compares a month with the average of up to three finished months before it.
- Averages round half up to cents.
- Merchants are grouped by the exact counterparty name, ignoring case and extra spaces. Payments with no counterparty, or only `POS terminal`, are totalled separately instead of ranked.
- Transactions without a value date cannot be placed in a month; their number is shown.

## Transfers between your own accounts

In **Review → Review transaction tags**, set **Between my own accounts** to **Yes — exclude from income/expenses**, then **Save changes**. Apply it to a group, use selected-group bulk actions, or expand **Details and transactions** for individual transfer choices. Mixed groups show **Mixed**; staged individual choices are identified separately. Use No or remove selected transfer markers to include transactions again, and **Undo last save** to reverse a successful batch safely. View and Dashboard retain transfer labels without editing controls. Both directions are supported, including when only one side is imported. Transfers remain in list counts but are excluded from dashboard totals and category bands.

Transfer status is an explicit human decision independent of category, review state and original direction. Descriptions such as `prenos na račun` help locate transactions but never automatically identify an own-account transfer. Marking one transaction does not create a rule for other transactions. No account pairing, automatic matching or AI call is performed. Reimports that link to the same transaction and tag refreshes preserve its marker. A separately created transaction starts unmarked.

The ordered `ledger_003.sql` migration adds `transactions.is_internal_transfer` (checked integer boolean, default 0), `transactions.transfer_revision` (nonnegative integer, default 0), and `transfer_changes` (owner/account/transaction references, batch ID, previous/new values, resulting revision, timestamp and optional Undo reference). Existing rows start unmarked; existing financial fields, tags, decisions and import provenance remain intact. Marker writes and their history commit atomically. Undo creates a new history entry and increments the revision, rejecting any action superseded by a newer decision.

Additive API contract:

- History and dashboard transaction entries include `is_internal_transfer` (boolean) and `transfer_revision` (integer). Existing fields and pagination are unchanged; transfer exclusion affects aggregates only.
- `PUT /api/ledger/transactions/{transaction_id}/transfer` accepts `{ "is_internal_transfer": true, "expected_revision": 0 }`. Both fields are required and strictly typed; extra fields are rejected. Saves require the current revision. An unchanged value with a current revision is a no-op with `batch_id: null`.
- `POST /api/ledger/transfer-changes/{batch_id}/undo` reverses that change only if its revision is still current. It requires no request body. Repeated Undo is rejected rather than overwriting subsequent decisions.
- Both write endpoints return `{ "batch_id": "…", "transaction_id": "…", "is_internal_transfer": true, "transfer_revision": 1 }` (values reflect the result). They use the server's local owner scope, return 404 for unknown or out-of-scope references, 409 for stale revisions/unsafe Undo, 422 for invalid save input, and 503 for storage errors. Writes make no provider requests. Failed saves retain the displayed status and expose an error with retry available.

Migration and workflow checks use disposable databases and a stub provider. Before running this version against an existing real database, obtain separate migration execution approval, take a consistent SQLite backup and verify restoration on a disposable copy. Preparing this migration does not authorize applying it to real data.


## Ledger review API and history

The immutable `tags_003.sql` migration adds `ledger_review_batches` and `ledger_review_changes`. The ordered `tags_004.sql` upgrade preserves their existing rows while adding explicit taxonomy ownership and prior stable category identities. It derives ownership from each existing batch and recovers category identity from its exact-rule revision binding, falling back to an exact name in the batch's original taxonomy version. Existing batch IDs, timestamps, decisions and transfer history remain intact. Batches retain trusted owner and taxonomy-version scope. Changes record reusable exact-rule before states/revisions once per group and affected transaction tag revisions/links to the existing transfer audit. Undo retains monotonic rule revisions using an inactive NULL-category rule when no previous exact rule existed. Saving and Undo use one SQLite write transaction, including cache-only resolution of affected ledger assignments. New imports continue using the same resolver and saved human memory; no per-transaction category overrides are created by Review.

- `GET /api/ledger/review/groups` accepts `search` (up to 200 characters), `direction` (empty, income, expense), `category`, `account_id`, inclusive ISO `date_from`/`date_to`, `needs_review`, `unreviewed`, `accepted_from_ai`, `import_id`, `limit` (1–100, default 50), and `offset` (0–1,000,000). It returns groups, total/limit/offset, current category names, account choices and `taxonomy_version`. Each group contains `id`, `namen`, `direction`, `counterparty`, `category` (null for mixed), `reviewed`, `needs_review`, `accepted_from_ai`, `count`, `transfer` (null for mixed) and an opaque `revision` covering membership and decision state. Filters never narrow an edit silently.
- `GET /api/ledger/review/groups/{id}/transactions` returns a history page, default 25, maximum 100, with the same offset bound. Unknown groups return an empty page.
- `POST /api/ledger/review/changes` requires `taxonomy_version` and 1–100 distinct `edits`. An edit contains group `id` and `revision`, optional `category`, optional boolean `transfer`, and optional `transfers` (up to 1,000 distinct `{transaction_id,value}` choices in that group). Individual transfer choices take precedence over the group transfer choice. Omitted/null category or group transfer values mean no edit. At least one decision is required per edit. Category edits are reviewed reusable exact rules. All affected saved transactions are checked against the preview revision before writing.
- `POST /api/ledger/review/changes/{batch_id}/undo` atomically restores that batch if the rule and affected decision revisions remain current. Category Undo re-resolves all current matches, including later imports, from the restored memory; it preserves newer independent overrides. Transfer Undo changes only the transactions originally changed.

- `GET /api/ledger/review/accept-preview?import_id=…` previews bulk acceptance of an import's unreviewed AI tags: only groups with a single non-Unknown category that do not need review qualify. It returns per-category group/transaction counts, the number of groups left for a person, a `digest` of the previewed groups/revisions/categories and the `taxonomy_version`.
- `POST /api/ledger/review/accept` with `{taxonomy_version, import_id, digest}` confirms exactly the previewed groups as one normal review batch (origin `ai_accept`, recorded by `tags_005.sql`), so it is Undo-able like any other save. If the qualifying groups changed since the preview, it returns 409 and saves nothing. Groups whose current rule came from an un-undone accept batch report `accepted_from_ai`; any later write clears that.

Writes return `{batch_id,saved}` with the affected group count. The server fixes owner scope to local. Invalid input returns 422, stale scopes/taxonomy/unsafe Undo return 409, unknown accounts/batches return 404 and storage failures return 503. Read/write errors do not expose stored financial records. These endpoints are additive; legacy review and individual-transfer APIs remain compatible. The new migration requires separate execution approval before real-data application, with a consistent backup and verified restore first.


If startup reports that an applied migration has changed, retain the recorded checksum and original migration artifact. Do not rewrite migration history or remove the database. `tags_003.sql` is restored byte-for-byte to its original applied version; the later changes belong to `tags_004.sql`. Migration-integrity failures return an explicit 503 identifying the component/version/file. Apply pending upgrades only after approval, a consistent backup and verified restoration; migration/restore tests use disposable synthetic databases.

The additive review read options are `sort=group_size|date_desc|date_asc|amount_desc|amount_asc` on `GET /api/ledger/review/groups`, and `search`/`sort` on `GET /api/ledger/review/groups/{id}/transactions`. Defaults remain compatible. Invalid sort values or oversized searches return 422; list counts and pages reflect the same filtered scope.
