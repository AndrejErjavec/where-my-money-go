# Transaction Categorizer: current feature brief for UI design

> UI design briefing only; not needed for code changes.

Snapshot: 30 October 2026. This brief describes the current repository working copy, including uncommitted ledger, dashboard, and transfer changes. It is a source-based feature inventory, not confirmation that those changes have been released or applied to a real database.

## 1. Product purpose and current scope

Transaction Categorizer is a single-user financial workspace for importing Slovenian bank CSV exports, keeping a permanent transaction history, assigning categories with saved human decisions and optional AI assistance, reviewing reusable category decisions, and exploring income and expenses.

The core user journeys are:

1. Import a bank export into a durable ledger.
2. Resolve potential overlaps with previously imported transactions.
3. Apply saved category decisions and optionally ask AI to classify uncovered descriptions.
4. Browse, search, filter, and sort saved transactions.
5. Explore income, expenses, and category breakdowns for a chosen period.
6. Mark transfers between the user's own accounts so they do not inflate income and spending.
7. Review CSV observation groups and save reusable category decisions, individually or in batches.
8. Upload a previously reviewed CSV to confirm its category mappings.

The app currently runs as a web client backed by a local server and SQLite database. There is no native mobile client, authentication, user profile, or multi-user sharing workflow. Its responsive web interface supports narrow screens.

CSV is an upload format. Review, View and Dashboard work from saved ledger transactions. Review groups those transactions, updates reusable category memory and immediately refreshes their effective tags; optional AI is confined to import/classification. Historical CSV observation APIs remain for compatibility and do not supply the web Review screen.

## 2. Navigation, appearance, and session behavior

The current app has four primary navigation destinations:

| Destination | Purpose |
| --- | --- |
| Dashboard | Income/expense totals, category charts, and a searchable transaction list. |
| Import | CSV ingestion, duplicate resolution, tagging status, and explicit tagging retries. |
| Review | Saved ledger groups, reusable category decisions, group and individual own-account transfer markers. |
| View | Paginated saved transaction history with date and direction filters. |

The initial destination is Import. “View” is the current navigation label for saved history; a redesigned label can be clearer without changing the capability.

The shell includes the product name, sidebar toggle, theme selector, a privacy explanation, and a reminder that saved human decisions take priority over AI suggestions.

- Desktop navigation can collapse.
- On narrow screens, navigation opens as a slide-out panel. Selecting a destination closes it. Escape closes it and restores focus to its trigger.
- Theme choices are Light, Dark, and System. System is the default; the preference is remembered in the browser.
- Switching destinations preserves selected files, duplicate choices, review drafts, and filters during the current page session.
- Refreshing or closing the page loses in-memory files, drafts, and filters. Saved transactions, saved decisions, and transfer markers remain on the server. Theme preference survives reloads.
- Review drafts trigger a browser leave-page warning where the browser supports it.

Current styling uses shadcn/ui with Base UI Luma, a cyan theme, Instrument Sans, and Phosphor icons. These describe the existing presentation rather than a requirement to retain its exact layout.

## 3. Shared concepts the interface must communicate

**Transaction actions:** Reassign category opens a dialog previewing the full exact description/direction/counterparty group and affected transaction count. The choice updates reusable category memory for saved and future matches, using the same conflict protection and Undo as Review. Existing transaction-specific overrides keep their precedence. Failed saves retain the category draft; a scope reload refreshes the preview without replacing the selection.

**Transaction names:** View and Dashboard show an **Actions** popup menu beside each transaction name, containing **Rename** and **Reassign category**. A dialog edits a name for that saved transaction only, with Save, Cancel and **Restore original name** when a custom name exists. Custom names appear in individual transaction displays with the original bank description beneath them. Matching, review groups, duplicate detection and AI requests keep using the original `NAMEN`; future transactions do not inherit a custom name. Dashboard search includes both names and original descriptions. Failed saves keep the typed draft; conflicts offer a reload of the current name/revision without replacing the draft. Closing the dialog cancels the draft. Names persist on the server; existing data requires the separately approved migration before use.

| Concept | Current meaning |
| --- | --- |
| Transaction | A saved financial event with a stable identity, account, value date, direction, exact amount, currency, description, and optional counterparty/booking date. |
| Description / NAMEN | Original bank payment-purpose text. It may be long, contain Slovenian characters, or contain personal information. |
| Direction | Income or expense, derived from the bank's credit/debit columns. Category does not determine direction. |
| Counterparty | The other party to the event: recipient for an expense, sender for income. It can be absent. |
| Account | The financial account associated with the import, distinct from a user login. |
| Category / tag | A classification such as Groceries, Housing, or Unknown. The app uses both “tag” and “category” labels. |
| Taxonomy | The allowed categories together with their definitions and examples. |
| Reviewed | An explicit human review state, separate from category. An AI suggestion is not human-reviewed. |
| Unknown | A valid category for ambiguity. Human-confirmed Unknown is a deliberate decision and blocks AI fallback. |
| Untagged | No currently valid tag. Dashboard groups missing and stale tags here, separately from Unknown. |
| Needs refresh | A previously stored ledger tag is no longer compatible with the current decisions or classification context. It must not be shown as authoritative. |
| Own-account transfer | An explicit per-transaction human marker excluding the event from dashboard totals and charts while retaining it in transaction lists. |
| Import | A saved ingestion record linking source rows to transactions. Several imports may reference the same financial event. |
| Review group | A normalized description + direction + counterparty combination from CSV review observations. One group can represent multiple observations. |

Amounts are EUR with two decimal places. Preserve exact values. The original numeric sign and the income/expense direction are independent: an expense is not guaranteed to have a negative displayed amount. The UI must communicate direction explicitly rather than relying on sign or color.

Value date is the main transaction date. Booking date is separate optional metadata. Historical records can lack a value date and display “Date unavailable.” Missing counterparties also need a clear fallback.

## 4. Import transactions

### Inputs and settings

The Import screen provides:

- A CSV file picker with a 10 MB maximum.
- An import-account selector populated by the server. The default local setup supplies one EUR account named Main account; the interface does not provide account creation or management.
- An enabled-by-default checkbox: “Use AI for descriptions without a saved tag.” Turning it off applies saved decisions/cache without provider calls.
- An expandable, read-only list of the active category names and definitions.
- An Import CSV action, disabled until settings and a file are available, and while processing.

The account identifier in the file must match the selected account. A previously unbound account is bound on its first successful import. A file must contain transactions for one account.

### File compatibility and validation

The ledger parser accepts semicolon-delimited UTF-8, UTF-8 with BOM, and Windows-1250 CSVs. Required fields are RAČUN, DATUM VALUTE, DOBRO, BREME, and non-empty NAMEN. Counterparty and booking date are optional. If VALUTA is absent, EUR is the explicit default; if present, it must contain EUR.

Exactly one of DOBRO and BREME must be populated per row. Supported dates are day.month.year and ISO year-month-day. Amounts accept supported decimal-comma/grouped formats or decimal-point formats, with at most two fractional digits. Unsupported currencies, invalid dates, ambiguous/invalid headers, malformed rows, and excessive precision are rejected. The full file is validated before financial rows are committed; malformed rows are not silently skipped.

Validation feedback can identify a physical CSV row number. Row numbers include the header and account for multiline quoted fields.

### Successful import and tagging status

Import saves financial transactions before external classification. The success notice distinguishes newly inserted transactions from links to existing ones.

A “Latest saved import” panel shows:

- The selected filename, retained only in the browser session.
- Number of transactions in the import.
- Number tagged and number awaiting tagging.
- Number reviewed and number Unknown or untagged.
- The latest classification error, if any.
- Latest tagging-attempt usage: AI calls, descriptions sent, input tokens, output tokens, and estimated USD cost, or cost unavailable.

“Tagged,” “reviewed,” and “Unknown” are different dimensions. A valid Unknown assignment can be covered by classification; it does not necessarily mean tagging is still pending.

Available follow-up actions are:

| Action | Effect |
| --- | --- |
| Check import status | Reads current coverage without changing tags or calling AI. |
| Apply saved tags | Refreshes the saved import from human decisions and compatible cached suggestions, with no AI call. |
| Continue AI tagging | Explicitly retries tagging on the saved import when pending work remains. Does not reinsert financial transactions. |

Each UI import/tagging attempt permits at most four provider requests. Larger or partially processed imports may need another explicit continuation. Processing is request-driven; there is no durable background-job progress stream or automatic retry loop.

### Failure and recovery

The design must distinguish “file could not be imported” from “transactions saved, tagging incomplete.” AI failure does not remove a successfully saved import.

If the network fails, the client may not know whether persistence completed. It keeps the selected file and duplicate choices and recommends retrying the same file. Re-uploading the same file, even under another filename, returns the existing import and does not create duplicates or automatically repeat AI work.

Upload settings have their own loading, error, and reload action. File errors, ingestion errors, and classification errors need distinct context.

The latest-import panel is session-only. After reload, users can re-upload the same CSV to recover its saved import reference and then explicitly continue tagging. There is currently no import-history browser to resume from.

## 5. Review possible duplicates

Identical file contents for the same account are recognized automatically. Overlapping exports with matching financial fields require explicit review because two real transactions can have identical dates, amounts, descriptions, and counterparties.

When overlap is found:

- The whole file waits; no new transaction or completed import is saved for that attempt.
- The user sees conflicting CSV row numbers and candidate existing transactions.
- Candidate details include description, value date, direction, exact amount/currency, counterparty, and transfer status where applicable.
- For each conflicting row, the user chooses an existing transaction to link, or explicitly chooses to create a separate transaction.
- Choices start unselected. Every conflict requires a choice before resubmission.
- A progress count shows how many conflicting rows have choices.
- Conflicts are paginated ten rows at a time; choices persist across pages.
- The final action becomes “Import with these choices.”

The server revalidates choices. A candidate may become stale, and the same existing event cannot be linked to multiple rows of one import. Financial similarity never silently merges events across files.

Candidate loading can fail independently. The user can reload matching transactions; linking a candidate without available details is disabled. File selection and valid choices survive failed submissions and navigation, but not a page reload.

## 6. Dashboard

### Overview scope

The dashboard summarizes the local owner's saved transactions across accounts. Current scope controls are:

- All time: no date bounds; the initial scope.
- Last week: trailing seven calendar days including today.
- Last month: trailing 30 calendar days including today.
- Last year: trailing 365 calendar days including today.
- Custom inclusive from/to dates, including a single open-ended bound.
- A category selected through a chart or category list, with a Clear category action.

Date shortcuts use the browser's local date. These are trailing periods, not previous calendar week/month/year. Transactions without a value date appear only when neither date bound is set.

### Totals and charts

The overview contains Total income and Total expenses, displayed as exact EUR amounts, plus separate income and expense category pie charts.

Totals sum absolute amount magnitudes according to recorded direction. They are directional volumes, not an account balance or signed net-balance calculation. Transactions marked as own-account transfers are excluded from totals and chart groups.

Each chart has an accompanying category list with category name, amount, transaction count, and matching color. Categories are ordered by amount, largest first; ties use name order. A zero-total chart has an explicit empty state.

Selecting a pie slice or category-list button filters both the overview and transaction list to that category across both income and expense. Missing/stale tags appear as Untagged; Unknown remains a separate category. Categories are keyboard-selectable, so chart interaction does not depend on color or pointing-device precision.

### Matching transactions

Below the overview is a paginated list of matching transactions, 25 per page, with:

- Description, value date, direction, signed amount/currency, and counterparty.
- Category or Untagged, with Needs refresh feedback for stale tags.
- Transfer status; mark/unmark/Undo actions live in Review.
- Matching count, current range, and Previous/Next controls.

Search matches literal substrings in descriptions and counterparties, ignoring Unicode case and surrounding query whitespace. It supports up to 200 characters.

Sorting offers newest date, oldest date, highest signed amount, and lowest signed amount. Newest first is the default. Sorting applies to all matches before pagination; undated transactions sort last for either date order.

**Search, sort, and list pagination affect only the transaction list. They do not change overview totals or charts.** Dates and selected category affect both. Transfers remain in the list and its count even though excluded from aggregates.

### Refresh, loading, and error behavior

- Refresh dashboard refreshes both overview and list; Refresh transactions retries only the list.
- Overview and list have independent loading/error states.
- Loaded content remains visible during refresh. A failed refresh identifies retained content as previous results.
- Invalid date ranges show feedback and retain previous content until corrected.
- Filter changes reset list pagination. Filters survive sidebar navigation and failed requests.
- Superseded network responses cannot replace newer selections.
- Search preserves focus and keeps the overview from collapsing during list updates.
- Empty matches show zero totals, empty charts, and a clear no-results list state.

## 7. Saved transaction history: View

View offers a dedicated “Saved transactions” browser with inclusive from/to value-date filters, All/Expense/Income direction choices, Refresh history, and 25-row pagination.

The history shows:

- Original description.
- Value date, or Date unavailable.
- Income/expense direction and exact signed amount/currency.
- Counterparty, or No counterparty.
- Booking date when available.
- Account identifier, or a missing-value fallback.
- Category, Not tagged, or Needs refresh.
- Reviewed/Not reviewed status when a valid tag exists.
- Tag provenance: AI suggestion, Saved decision, or Unresolved.
- Own-account transfer marker; editing controls live in Review.

Default order is newest value date first, with undated records last. Filters reset pagination. Loading, error, previous-results, and no-results states are present. History is durable across reloads and does not require uploading the original CSV again.

Text search, category drill-down, and user-selectable sorting are currently in Dashboard rather than this history screen. Browsing either screen never calls AI or refreshes saved tags automatically.

## 8. Transfers between the user's own accounts

Review transaction tags integrates a separate “Between my own accounts” field alongside category selection. Users stage group changes, selected-group bulk actions or individual transfer choices in expanded transaction details, then save one atomic batch. There is no separate transfer-review section. View and Dashboard display the resulting status.

Marking an event:

- Keeps it visible with its original financial fields and category.
- Adds an explicit “Transfer between own accounts · excluded from totals” label.
- Excludes it from dashboard income, expenses, and category charts.
- Leaves it in transaction-list counts.
- Works for income or expense, even if only one side of the transfer is imported.

The marker is independent of the Transfers category. Assigning that category does not itself exclude an event from totals. Descriptions never automatically mark transfers. There is no pairing of outgoing and incoming legs, automatic detection, or reusable transfer rule.

The latest successful review batch offers “Undo last save” during the session. Writes and Undo use revisions; a stale save or unsafe Undo is rejected instead of overwriting a newer decision. Failed requests retain the displayed state and expose an error. Durable marker state survives reloads, reimports linked to the same transaction, and category refreshes. A separately created transaction starts unmarked.

## 9. Review reusable category and transfer decisions

Review transaction tags reads saved ledger transactions grouped by normalized NAMEN, direction and counterparty. Missing counterparties are a specific context. Counts refer to distinct transactions, independent of repeated or overlapping imports. No filenames, source-file selector, row references or CSV upload appear in Review.

Needs review shows unresolved or unreviewed Unknown groups; All transactions includes all groups and temporary skips. Mixed category/transfer groups are legitimate and explicitly displayed. Search, direction, category, account and inclusive value-date filters find groups, with 50 groups per page. Account/date filters match groups containing a matching transaction; editing still applies to the full displayed group count, including transactions outside the filters. This scope is explained beside the controls.

Each row shows selection, description, count, direction, counterparty, category picker and Between my own accounts. Details and transactions expands saved events with original description, dates, exact amounts, account, counterparty and current transfer label. Details paginate 25 events at a time and provide individual transfer checkboxes. Group transfer fields display Mixed when saved values differ and Individual choices staged when applicable.

Users can choose a category, confirm Unknown as reviewed, stage group/individual transfer decisions, select groups across filters and pages, apply a category or transfer value in bulk, clear selections or Skip for now. Hidden selected groups are identified. Drafts survive filtering, pagination, failed requests and sidebar navigation. Refresh mappings clears temporary skips and reloads current data.

Save changes shows affected group/transaction counts and atomically commits exact reusable category rules, effective ledger tags, transfer markers and combined history. Category rules apply to matching saved and future transactions; transfer choices affect only explicitly previewed saved events. Existing transaction-specific category overrides retain precedence. Category names never implicitly exclude transactions from totals. Confirmed Unknown blocks AI fallback.

Membership, taxonomy and decision revision conflicts reject the entire batch and retain drafts. Discard changes clears drafts. Undo last save atomically restores prior decisions only when newer decisions would not be overwritten, and is unavailable while new drafts remain. Category save/Undo immediately re-resolves affected ledger assignments without AI; View and Dashboard refresh accordingly.

## 10. CSV scope and compatibility

The web UI accepts CSV only during Import. Review uses the database and needs no reviewed-CSV upload. Historical reviewed-category upload and CSV observation APIs remain API-only compatibility capabilities; their data and history are preserved. They cannot manufacture complete ledger events from incomplete metadata.

## 11. Category memory and AI assistance

The resolver prioritizes applicable human decisions over compatible AI suggestions. Exact context decisions take precedence over legacy broad description mappings. Repeated descriptions are deduplicated before AI requests, and suggestions are reused only when their taxonomy/classification context is compatible.

The default category set contains 28 categories:

| Category | Category |
| --- | --- |
| Bank fees | Books / services |
| Cafés / bars | Car / fuel |
| Cash withdrawals | Clothing / shoes |
| Education | Entertainment |
| Food / snacks | Gifts / events |
| Gifts / interest | Groceries |
| Health / personal care | Home / hardware |
| Housing | Income |
| Investments / crypto | Lottery / gambling |
| Phone / internet | Reimbursements / refunds |
| Restaurants | Shopping (unspecified) |
| Sport / outdoor | Subscriptions / digital |
| Technology | Transfers |
| Transport / parking | Unknown |

Definitions and examples guide classification. AI outputs are restricted to allowed categories. The active ledger taxonomy is read-only in the current web interface; there is no category-management screen.

Only opaque batch-local identifiers, NAMEN text, and category names/definitions/examples are sent to AI. Dates, amounts, counterparties, account identifiers, and other CSV fields stay on the backend. NAMEN itself can contain personal information, so the copy must not imply complete anonymity. Provider response storage is disabled.

AI calls can incur provider charges. The displayed USD estimate uses configured token rates and is not an authoritative billing total. Browsing, searching, charts, manual review, transfer changes, and saved-tag-only refreshes do not call AI.

## 12. Existing API-only capabilities

These implemented capabilities have no reachable control in the current main web navigation. If included in a new design, label them as newly exposed workflows requiring client implementation.

- Categorize a bank CSV and download a categorized CSV, using custom allowed categories with optional definitions/examples.
- Recategorize an uploaded bank export or previously categorized CSV using saved decisions/cache only, download the result, and report changed/Unknown row counts without AI calls.
- List and edit legacy broad description-category mappings, individually or in batches.
- Read import status and explicitly classify a known saved import through its ID.
- Query ledger history with additional account/import/taxonomy filters beyond those exposed in the current history UI.

Legacy CSV export uses semicolon delimiters and UTF-8 BOM and preserves the supported original decimal-comma amount spelling. It requires a supplied CSV; there is no current web-ledger export button or promise to recreate the original uploaded bank file from saved data.

## 13. Persistence and current limits

Transactions, structured import provenance, category memory, saved review decisions/history, and transfer markers persist on the server. Ledger uploads do not archive original CSV bytes or filenames. Historical CSV observation APIs retain their existing filenames and row references for compatibility; the current Review UI does not expose them.

The current UI does not provide:

- Login, signup, multi-user access, sharing, or permissions.
- Native mobile clients, offline synchronization, or cross-device draft recovery.
- Automatic bank connections, scheduled ingestion, or other file-format importers.
- Manual transaction creation, financial-field editing, transaction deletion, or splitting.
- Transaction-specific category exceptions in the UI; category edits update exact reusable context rules.
- Category creation/renaming/deletion or a taxonomy-management screen.
- Account creation/management, currency conversion, or currencies other than EUR.
- Transfer pairing or automatic own-account transfer recognition.
- Budgets, goals, recurring-payment tracking, forecasts, alerts, or scheduled reports.
- Balance reconciliation, an account-balance dashboard, or richer time-series insights.
- An import-history management screen, background-job monitor, or automatic AI retry.
- Fuzzy matching, aliases, or a configurable advanced rule builder.

Some of these exist in architecture proposals or internal foundations. They should not appear as functioning product features without a separate implementation scope.

## 14. Design coverage for web and future mobile

The navigation and layouts may evolve, but the design should cover the existing operations and preserve their semantics. Mobile designs can express the same tasks with native components; there is no selected native framework or current native implementation to reproduce.

Provide designs for:

1. First use with no saved transactions, upload settings loading, and settings unavailable/retry.
2. File chosen, AI enabled/disabled, validation failure, processing, and saved-import results.
3. Duplicate review with no selections, partial selections, multiple candidate events, pagination, candidate-loading failure, and failed resubmission.
4. Saved transactions with incomplete AI tagging, usage/cost feedback, saved-tag refresh, and explicit AI continuation.
5. Dashboard with populated/empty charts, category selection, date shortcuts/custom range, invalid dates, and category clearing.
6. Transaction search, sorting, pagination, no matches, list-only loading, and previous results after failure.
7. Dedicated history with filters, missing dates/counterparties, provenance, review state, stale tags, and empty/error states.
8. Transfer marked/unmarked, saving, error, Undo available, and conflict/unsafe Undo feedback.
9. Review queues with individual/bulk edits, hidden drafts, selection, original-tag details, reviewed Unknown, skip, save, discard, conflict, and Undo.
10. Reviewed-category upload success/failure and Light/Dark/System appearance.

Preserve accessible labels, keyboard operation, visible focus, meaningful loading/status announcements, and readable long descriptions, account identifiers, and amounts. Category and direction must remain understandable without color. On small screens, users still need full transaction context before choosing duplicate links or changing reusable rules.

## 15. Evidence and verification scope

This inventory was checked against the current [README](../README.md), [architecture agreement](architecture.md), application routes/models, React components, and relevant backend and browser test definitions. In particular, implementation in `frontend/src/features/dashboard/`, `frontend/src/features/ledger/`, `frontend/src/components/review-panel.tsx`, and `frontend/src/App.tsx` establishes the reachable web functionality.

The original inventory was source-based. The unified-review update was verified with backend/frontend checks, all 14 mocked browser workflows and the real-API integration workflow using disposable databases and a stub AI provider. Desktop/mobile screenshots were inspected. No live AI calls or real-data migration are part of that verification.
