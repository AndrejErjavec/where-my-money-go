# Glossary

Terms as this project uses them. Slovenian bank-CSV column names come first because the code and UI keep them verbatim. Each entry points to the document or module that owns the detail; where this file and those disagree, they win. Current behavior is separated from planned work at the end.

## Bank CSV vocabulary

| Term | Meaning |
| --- | --- |
| **NAMEN** | "Purpose": the bank's free-text description of a payment. It is the only transaction text sent to the AI provider, and the basis of matching, Review grouping and fingerprints. It can contain personal data. Original text is always preserved; the normalized form is used only for comparison. |
| **RAČUN** | The bank account number in the export. Normalized by removing whitespace and uppercasing. The first completed import binds it to an account. |
| **DATUM VALUTE** | Value date. Used as the transaction date. Older rows imported before `ledger_002` have none (null) and sort last. |
| **DATUM KNJIŽENJA** | Booking date. Optional, stored separately and never used as a substitute for the value date. |
| **DOBRO / BREME** | Credit / debit columns. Exactly one is filled per row. DOBRO means income and BREME means expense, except that a *negative* BREME is treated as income with a positive amount (see [README](README.md#negative-breme-amounts)). |
| **UDELEŽENEC - NAZIV** | The counterparty's name. Falls back to a legacy `recipient` column. |
| **VALUTA** | Currency. Only EUR is supported; a missing column defaults to EUR, an unsupported value is rejected. |
| **`POS terminal`** | A placeholder counterparty on pending card payments. It is listed in `PLACEHOLDER_COUNTERPARTY_KEYS`. When the executed row arrives, the pending row is linked to it and its counterparty is rewritten. Insights does not treat it as a merchant. |

## Core domain terms

| Term | Meaning |
| --- | --- |
| **Ledger** | The permanent record of saved transactions in SQLite. After an upload it is the only source for Review, History, Dashboard and Insights. CSV is an input format, not a data store. |
| **Transaction** | One financial event: account, value date, direction, exact amount and currency, original NAMEN and counterparty. Its category never changes its direction, amount or counterparty. |
| **Direction** | `income` or `expense`. Stored independently of the amount's sign and of the category. |
| **Amount** | Stored as signed integer cents (minor units) with a currency; the API uses exact decimal strings. Binary floating point is never used for money. Excess precision is rejected, not rounded. |
| **Owner** | The scope that private data belongs to. Currently always the single local owner `local`; this is a data boundary, not authentication. |
| **Account** | A financial account of the owner, distinct from a user identity. Initially one default EUR account, named *Main account*. |
| **Source** | `imported` (from a CSV) or `manual` (hand-entered). Shown as a **Manual** badge and usable as a list filter. |
| **Manual transaction** | A transaction added by hand with **Add transaction**. It is never linked to a later CSV row, so importing the same payment saves both until you delete one. |
| **Display name** | An optional custom name for one transaction. It affects presentation and search only; NAMEN stays authoritative for matching, grouping, fingerprints and AI. Has its own `name_revision`. |
| **Between my own accounts** | The explicit per-transaction transfer marker (`is_internal_transfer`). Marked transactions stay in lists and counts but are excluded from income, expense, category totals and Insights. It is a human decision and is never inferred from wording such as "prenos na račun" or from a category. |
| **Return / refund** | Money coming back for a purchase, recorded on the expense. It can link an incoming transaction or be a typed amount (cash, or not yet imported). Returns are summed per purchase and never exceed it. |
| **Net amount** | A purchase's amount minus its returns. A linked incoming transaction also counts as that much less income so money is not counted twice. The original `amount` is unchanged. |
| **Fully returned** | A purchase whose returns equal its amount. It counts nowhere, and the Dashboard lists it separately, though History still shows it. |
| **Delete (permanent)** | Removes a transaction and its own review, override, import-link and transfer history atomically. It cannot be undone in the app. Category memory is kept. |
| **Tombstone** | A row in `deleted_transactions` holding only the one-way fingerprint of a deleted *imported* transaction, so overlapping future imports leave it out ("Left out N you deleted earlier"). Manual entries leave none. |

## Import and deduplication

| Term | Meaning |
| --- | --- |
| **Import** | A record of one file ingestion: account, SHA-256 file hash, parser version, row count, status. No filename or file content is stored. One transaction can be linked from several imports. |
| **Import row** | A link between an import and a physical CSV line (the line a record starts on), to a transaction or an unresolved status. |
| **File hash** | SHA-256 of the uploaded bytes. The same account and hash returns the existing import (`already_imported`), so a renamed copy is still recognized. It does **not** show that two transactions are the same event. |
| **Fingerprint** | A versioned, non-unique hash of value date, direction, signed cents, currency, normalized NAMEN and normalized counterparty. Used to match overlapping exports. Version 1 fingerprints belong to old rows with no value date. |
| **Occurrence index** | Position of an identical row within one file. Matching works one occurrence at a time, so legitimately repeated payments are preserved and each existing transaction is reused at most once per import. |
| **Overlapping export** | A file containing some already-saved transactions. Matches are reused automatically and only the excess occurrences are inserted. |
| **Needs review (import)** | An upload where historical candidates lack a value date and so cannot be matched safely. It returns 409 with candidate IDs and writes nothing. Resubmit the same file with per-row `decisions` that link an existing transaction or explicitly create a new one. |
| **Parser** | `csv_service.parse_transactions`. Validates the whole file before anything is written and accepts UTF-8 (with or without BOM) and Windows-1250. |
| **Negative BREME repair** | A manual, backed-up command that corrects earlier negative-BREME rows imported as expenses. A dry run is the default; `--apply` is required to change data. |
| **Classification status** | Describes tag coverage of an import (`pending`, `partial`, `completed`). Separate from import `status`, which describes persistence. |

## Categories, tags and decisions

| Term | Meaning |
| --- | --- |
| **Taxonomy** | The owner's set of allowed categories with definitions and examples. It has a revision and a fingerprint and is edited on the Categories page. `Unknown` is always present and cannot be deleted. |
| **Category** | An entry in the taxonomy with a stable ID. Renaming keeps the ID, so decisions, Review history and Undo follow it. |
| **Category color** | Presentation only, stored outside the taxonomy fingerprint. Changing it creates no revision and never invalidates AI tags. It is never sent to the AI. |
| **Tag** | A transaction's effective category, stored as a snapshot in `transaction_tags`. It is derived, not authoritative, and is refreshed by re-resolving. |
| **Untagged** | A transaction with no valid current tag, including one whose stored tag is stale. Distinct from a valid `Unknown`. |
| **Unknown** | A real category. A *confirmed* Unknown is a human decision and blocks AI fallback. An AI-produced Unknown is cached and counts as covered, but remains unreviewed. An *unresolved* Unknown means classification is still needed. |
| **Tag memory** | The durable store of human decisions plus the regenerable AI suggestion cache. Called "cache" in code, but the database also holds durable user data. |
| **Confirmed decision / rule** | A human choice with explicit scope, category ID, review state and revision. Authoritative. Never replaced by AI and never removed by clearing the suggestion cache. |
| **Exact context rule** | A confirmed decision matching one *context*: normalized NAMEN + direction + counterparty. It outranks a broad mapping. |
| **Context** | The triple of normalized NAMEN, direction and counterparty. A missing counterparty is its own value, never a wildcard. No fuzzy matching or aliases are applied. |
| **Broad mapping** | A legacy description-only confirmed category, applied regardless of direction or counterparty. Ranked below exact rules. |
| **Override** | A durable per-transaction category decision. It has the highest precedence. Existing overrides are respected, but Review does not create new ones. |
| **AI suggestion** | A reusable AI category tied to taxonomy version and fingerprint, model, prompt version and normalization version. A suggestion is reused only when all of these match. It is never promoted to a human decision. |
| **Precedence** | Override → exact confirmed rule → broad mapping → compatible AI suggestion → `Unknown`. Implemented in `tag_resolution.py`. |
| **Review state** | Whether a person has confirmed a decision. Independent of the category. |
| **Normalization** | NFKC, case-folding and whitespace collapsing, applied to keys for matching only. Original text is preserved. |
| **Resolve / re-resolve** | Computing effective tags from stored decisions and compatible suggestions, without calling AI. Review saves and Undo do this atomically for the affected transactions. |
| **Stale tag** | A stored tag that no longer fits the current taxonomy, classifier or higher-priority decisions. Returned as `tag: null` with `tag_stale: true`. |
| **Taxonomy change log** | `taxonomy_change_log` records human decisions cleared when their category was deleted, for recovery. |

## Review

| Term | Meaning |
| --- | --- |
| **Review group** | Saved transactions sharing one context, shown as one row in **Review transaction tags**. Counts are distinct saved transactions regardless of how many imports reference them. Edits apply to the whole group, including members outside the current filters. |
| **Needs review / All transactions** | The two Review views. The first is the queue of groups lacking confirmed decisions; the second adds resolved and legitimately mixed groups. |
| **Mixed** | A group whose members differ in category or transfer status. It is not an error by itself. |
| **Skip for now** | Temporarily hides a group from the queue. |
| **Leave Unknown / reviewed** | Confirms an ambiguous group as Unknown, which blocks AI fallback. |
| **Draft** | Unsaved edits kept in browser memory across filtering, paging, navigation and failed saves. They are discarded only when the server confirms a save or the page is closed. |
| **Batch** | One **Save changes** action: category rules, effective tags, transfer markers and history, committed in one SQLite transaction. |
| **Revision** | A counter used for optimistic concurrency. Groups, transactions, names, returns and the taxonomy each have one. A save with a stale revision is rejected as a whole with 409, and no partial save occurs. |
| **Undo** | Reverses one batch only if every affected decision is still current. It never overwrites newer decisions. |
| **Origin (`person` / `ai_accept`)** | Whether a review batch was a person's save or a bulk acceptance of AI tags. |
| **Accept AI tags** | A bulk action on an import. It is previewed (`digest`) and then confirmed as one Undo-able batch. Only groups with a single non-Unknown category that do not need review qualify. A changed digest returns 409. |
| **`accepted_from_ai`** | Marks groups whose current rule came from an accept batch that has not been undone. Any later write clears it. |
| **Try AI tagging** | The explicit Review action that sends only still-uncovered NAMEN to the provider. It is bounded to 100 groups, 1,000 transactions and four provider requests. |
| **Re-tag** | The explicit, bounded AI re-tag offered after saving a taxonomy edit. It never changes human decisions or a confirmed Unknown. |
| **Activity log** | The last ten AI tagging attempts, held in browser memory only. |

## AI and privacy

| Term | Meaning |
| --- | --- |
| **AI payload** | Only opaque batch-local IDs, NAMEN, and category names, definitions and examples. Never dates, amounts, counterparties, account identifiers, owner identity or other columns. The provider's `store` option is `False`. |
| **Provider** | The OpenAI Responses API adapter (`LedgerAIProvider`, default model `gpt-6-luna`), with a 30-second timeout and `max_retries=0`. |
| **Batch (AI)** | One provider request of at most 75 distinct descriptions. Each operation has a budget of four requests by default. |
| **Checkpoint** | A valid AI batch saved to suggestion storage before assignments are applied. Retries reuse it and send only the remaining misses. |
| **Partial / failed / `taxonomy_changed` / `conflict`** | Non-complete classification outcomes. A failed attempt still returns HTTP 200 with `classification.status="failed"`, and saved imports stay saved. |
| **Cache-only** | A pass that uses only human decisions and cached suggestions. It makes no AI call and needs no credentials (**Apply saved tags**, `classify: false`). |
| **Recategorize** | Re-resolving existing decisions and cache. By rule it never calls the AI provider. |

## Insights and Dashboard

| Term | Meaning |
| --- | --- |
| **Dashboard** | Totals, category bands, pie charts and a transaction list for a date range. Totals use directional magnitudes (absolute amounts by stored direction), not a signed balance, and exclude transfers and returned money. |
| **Category band** | The proportional strip of category amounts. The top six categories by amount are shown, with the remainder under **Other categories**. |
| **Insights** | The page on how money changes over 3, 6 or 12 months or all time: headline tiles, cash flow, category trends, what changed, top merchants and biggest expenses. Read-only, with no AI calls. |
| **Partial month** | A month that has not ended, or the first or last month with data when more than seven days are missing at an edge. It is charted but left out of averages, net saved, savings rate and comparisons. |
| **Gap month** | A month with no saved transactions. It is a gap, not zero spending. |
| **What changed** | Compares a month with the average of up to three finished months before it. |
| **Savings rate / net saved** | Net saved is income minus expenses over the finished months. Savings rate is net saved as a share of income. Averages round half up to cents. |
| **Merchant** | A counterparty grouped by exact name ignoring case and extra spaces. Payments with no counterparty, or only `POS terminal`, are totaled separately instead of ranked. |

## Storage and operations

| Term | Meaning |
| --- | --- |
| **Migration** | An ordered SQL file in `app/migrations/`, tracked per history (`cache`, `review`, `ledger`, `tags`) in `schema_migrations`, with checksums. Applied files are immutable; changes go in a new numbered file. |
| **Real database** | The user's actual SQLite file under `data/` (default `data/category_cache.sqlite3`, set by `CACHE_DB_PATH`). Not to be opened or used for verification. Tests use disposable databases with synthetic data. |
| **Approval gate** | A point where AGENTS.md requires explicit human approval first. Examples are applying a migration to real data, paid AI calls, reading real financial records, and commits. |
| **Backup and restore rehearsal** | Before any approved real-data migration: take a consistent SQLite backup and verify restoring it on a disposable copy. |
| **Disposable database / synthetic data** | A throwaway database populated with fictional rows. It is the only data tests and checks may use. |
| **Stub provider** | A fake `LedgerAIProvider` used in tests so no live AI call is made. |
| **WAL** | SQLite write-ahead logging, enabled on every connection along with foreign keys and a ten-second busy timeout. |
| **PWA / offline page** | The installable web app. Its service worker caches only the public `/offline.html` reconnect page and never API data, uploads or writes. |

## Legacy and planned

| Term | Meaning |
| --- | --- |
| **Legacy flow** | The original description-only CSV categorization (`main.py`, `review.py`, `cache.py`, `categorizer.py`). Kept for compatibility, with no new features. Its decisions, observations and Undo history are preserved. |
| **Observation** | A legacy per-CSV-row review record. It cannot be turned into a ledger transaction because it lacks dates and amounts. |
| **Salt Edge integration** | Planned, not started and not approved: replacing manual CSV upload with bank-data access via the Salt Edge account-information API. It needs approval for a new provider, credentials, likely a schema change and possibly scheduled sync. Open issues: exact rules key on CSV NAMEN text that Salt Edge descriptions may not reproduce, overlap between CSV history and synced transactions (the fingerprint includes NAMEN), and callbacks needing a reachable HTTPS endpoint. |
| **Recurring tracking, multi-user, mobile client** | Planned capabilities noted in the architecture. Expected recurring payments would stay separate from actual posted transactions. Multi-user access requires authenticated ownership enforced in every query first. |

## Related documents

- [AGENTS.md](AGENTS.md): working rules and approval gates
- [docs/code-map.md](docs/code-map.md): where each module, route, migration and test lives
- [docs/architecture.md](docs/architecture.md): product boundaries, domain concepts and ADRs
- [docs/ledger-review-design.md](docs/ledger-review-design.md): Review, matching and transfer behavior
- [README.md](README.md): setup, user-facing behavior and API contracts
