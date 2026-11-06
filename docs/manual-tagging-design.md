# Manual transaction tagging design

> **Historical.** Early design rationale, mostly superseded by [ledger-review-design.md](ledger-review-design.md) and [architecture.md](architecture.md). Not needed for code changes; see [code-map.md](code-map.md) for what exists.

Analysis date: 13 October 2026. This document proposes a design; it does not change application behavior or saved tags.

The current unified Review implementation now reads saved ledger groups, updates reusable exact category rules and supports independent transfer markers. See [README.md](../README.md) for current behavior; CSV observation and file-filter descriptions below remain historical design context.

## Evidence from the current data

Source: `/Users/andrej/Downloads/main_acc-categorized.csv`, compared with the current confirmed mappings in `data/category_cache.sqlite3`. CSV tags and current cache tags are different snapshots and are distinguished below.

| Observation | Result | Design implication |
| --- | --- | --- |
| Transactions | 2,302: 1,803 expense, 499 income | Direction is transaction data, separate from category. |
| Descriptions | 644 original spellings; 628 after existing normalization | Preserve original text; use normalized keys for matching. |
| Repeated descriptions | 190 groups account for 1,864 transactions, or 81.0% | One decision should cover repeated matching transactions. |
| Description/type/recipient combinations | 705 | Use these combinations as the default editable group. |
| Descriptions with multiple recipients | 42 | A description-only tag can have unintended reach. |
| Descriptions with both directions | 11 | Split income and expense in the editing view. |
| Conflicting original tags by description | 2 groups, 4 transactions | Preserve differences instead of choosing a winning tag. |
| Conflicting original tags by description/type/recipient | 0 groups | This grouping separates the known collisions in this file. It is not proof that future transactions in one group always have the same purpose. |
| Distinct normalized counterparties | 400, including a missing-value group | Normalize names conservatively; do not infer identities. |
| Missing counterparties | 11 transactions | Missing is its own state, not a wildcard match. |
| Current cache Unknown | 166 description mappings affecting 411 transactions in this CSV, across 189 context groups | Show both unresolved group count and affected transaction count. |
| Ten largest unresolved context groups | 171 transactions, 41.6% of current unresolved transactions | Sort unresolved work by occurrence count. |
| Same recipient/type, different original tags | 39 groups covering 613 transactions | Recipient-only rules require explicit review and preview. |

These counts use case folding, Unicode NFKC normalization, and collapsed whitespace. Repeated imports are not included in these transaction counts.

## Patterns worth supporting

1. **Repeated merchant purchases.** `Bistro Villa Domus` has 150 transactions, `SPAR KOPER 2` 126, and `INTERSPAR KOPER` 125. These support efficient group editing. `INTERSPAR REST KOPER` has 61 transactions tagged Restaurants, while `INTERSPAR KOPER` is Groceries: a broad `INTERSPAR` rule would lose a useful distinction.
2. **Generic descriptions shared by unrelated counterparties.** `PLAČILO` has 22 transactions, two directions and 11 counterparties. `PRILIV NA RAČUN` has 23 transactions and nine counterparties. Show each direction/counterparty combination separately, even when the existing tag is identical.
3. **Personal settlements in either direction.** Descriptions such as `KAVA`, `pica`, `kino`, and `vračilo` occur as incoming or outgoing transactions. Incoming money with a food description is not automatically salary, and outgoing money is not automatically consumption. Do not restrict tag choices using direction.
4. **Recurring descriptions with changing references.** The `Studentska ponudba ALL IN` family has changing invoice IDs, dates and amount spellings. One 11-description template currently spans Phone / internet, Subscriptions / digital and Unknown in the original CSV. Its counterparties include `CF Fitness d.o.o.` and `CLEVER FIR DEVELOPMENT DOO`. This suggests a manual check of Sport / outdoor; neither the correct category nor the relationship between those companies has been verified. Suggest grouping these entries, not automatically retagging them.
5. **Counterparty aliases and spelling variants.** `PIZZERIJA ATRIJ d.o.o.` and `Pizzerija-Atrij` are plausible merchant variants. Legal names and abbreviated personal names also vary. Propose aliases with examples and require a deliberate merge. Keep originals available.
6. **Sparse, opaque descriptions.** Single letters, punctuation and short personal messages contain little classification evidence. Their counterparty and direction help a human recognize the transaction. Offer a transaction-specific exception when even the same context group contains different purposes.

## Primary review screen

Open on a full-width **Needs review** table. Use tabs for Needs review, Inconsistent tags, and All tagged. The primary table keeps the requested four columns:

| NAMEN | Type | Recipient | Select tag |
| --- | --- | --- | --- |
| Bc-KP-Carpacciov-trg — 37 transactions | Expense | Bc-KP-Carpacciov-trg | Search categories… |
| PLAČILO — matching transaction count | Expense | One counterparty | Search categories… |

One row represents a normalized description + actual direction + normalized counterparty. Put occurrence count, suggested tag, reason for review and pending status beneath the existing cell content; do not add permanent columns for these details. Maintain original spelling in an expandable detail panel.

Use **Recipient** as requested, with a short explanation that it is the sender for incoming transactions. A future label of **Counterparty** would describe both directions more accurately.

- Sort Unknown groups by transaction count descending. Show the inconsistent-tag queue separately and expose its count prominently.
- Add search across description and counterparty, plus direction, tag and current-file filters. Searching must not erase drafts.
- Use a searchable category picker with recent choices at the top and all categories available. Existing reviewed decisions may supply suggestions, with their source shown. Do not call an uncalibrated score a confidence percentage.
- Expand a row to show its original descriptions, directions, counterparties, tags and source-file/row references. Similar-description candidates and alias suggestions appear here with match reasons.
- Selecting a tag applies to the current exact group by default. Show **Applies to 37 matching transactions** beside it. Changes to matching future imports are explicit in this wording.
- Offer **Apply to selected groups** for batch work. Display selection count and affected transaction count. Changing filters preserves the selection and states if selected groups are hidden.
- Offer **Apply to similar transactions…** as a secondary action. Preview the match list, excluded exceptions and tag distribution. Default to unresolved transactions; overwriting already reviewed groups requires deliberate selection.
- Add **Leave Unknown / reviewed**, **Skip for now**, and **Only this transaction** in the detail panel. Unknown is a category; reviewed and skipped are workflow states, so unresolved work cannot be inferred from the tag alone.
- Keep a sticky footer with one **Save changes (N groups / M transactions)** button and Discard changes. Rows retain their place while editing; remove resolved rows only after a successful save. Keep keyboard focus stable.
- After saving, offer Undo for the saved batch and show how many existing files can be updated. Saving a rule and rewriting exported CSV files are separate actions.

Avoid a rule-building form on every row. Show the simple category picker first; broader matching scopes are secondary controls with concrete previews.

## Matching and storage

SQLite remains adequate for this application's current size. The important change is separating transaction observations, durable human decisions and disposable AI results.

| Entity | Minimum fields | Purpose |
| --- | --- | --- |
| imports | id, owner/account scope, filename, content hash, imported_at, parser_version | Track files and make repeated identical uploads idempotent. |
| observations | id, import_id, row_index, raw/normalized NAMEN, direction, raw/normalized counterparty, imported_tag | Retain each observed combination and accurate per-file counts. |
| categories | stable id, name, definition, active/version | Renaming a label does not break reviewed assignments. |
| rules | id, owner/account scope, scope_kind, match fields, category_id, review_state, origin, revision, active | Store explicit manual choices and their reach. |
| transaction_overrides | observation_id, category_id, review_state, revision | Handle a one-off purpose without changing a group rule. |
| ai_cache | normalized_description, taxonomy_hash, model/prompt/normalization versions, category_id | Reuse description-only AI suggestions. |
| change_batches and changes | batch id, actor, previous/new values, affected IDs, revisions, timestamp | Atomic saves, history and undo. |
| counterparty_aliases | original key, canonical id, approval provenance | Support user-confirmed identity merges without erasing source text. |

Direction is stored as income or expense on observations. **Both** is an aggregate display result, never a transaction direction. Counterparties remain individual records, not a semicolon string used as a matching key.

Do not deduplicate observations solely by the four displayed values: distinct real transactions can have identical descriptions, directions, counterparties and tags. Identify observations by import and row. Use a bank transaction ID for cross-file deduplication when available; otherwise flag possible overlap and compute review counts within the selected file until overlap is resolved. A file hash only detects identical files.

Store only the metadata needed for the review feature by default. For later downloads, either let users re-upload their CSV or offer an explicit saved-file feature with retention/deletion controls. File/row references alone cannot reconstruct a complete CSV. Saved source files, if enabled, remain immutable; download a new revision.

## Rule resolution

Evaluate matching decisions in this order:

1. Transaction-specific manual override.
2. Exact NAMEN + direction + counterparty manual rule.
3. NAMEN + direction manual rule, explicitly approved for all counterparties.
4. Counterparty + direction + approved description pattern rule.
5. Counterparty + direction manual rule, explicitly approved across descriptions.
6. NAMEN-only manual rule, explicitly approved across directions/counterparties; existing legacy choices start here.
7. Compatible description-only AI cache suggestion.
8. Unknown.

The UI need not expose all scope kinds initially. Start with exact groups, transaction exceptions, and explicit selected-group batches. Add broad recipient and description-pattern rules later.

Every broad rule has an inspectable scope and preview. If two equally specific rules disagree, stop at Needs review and show both; timestamps must not silently choose the winner. A narrower manual exception survives a broader rule. An explicit reviewed-Unknown decision blocks fallback, while an imported or generated Unknown remains unresolved.

Normalize NAMEN and counterparties separately. Preserve meaningful words such as `REST`, numbers that may identify merchant branches, accents and legal entity distinctions. Date/invoice/number stripping may produce similarity candidates, but never silently change exact matching. Merchant aliases and patterns become automatic rules only after the user approves their scope.

The AI continues to receive only NAMEN and category guidance. Direction, counterparties, rule previews, observations and user choices are processed locally. Manual rules can use local context without expanding the AI payload.

## Service behavior

- One shared resolver serves new imports, review previews and recategorization of existing files.
- Server-side review endpoints support filters, pagination, stable group IDs, counts, original-tag distribution, effective tag and matching rule explanation.
- Batch preview returns affected observation IDs, files, existing reviewed matches, exclusions, conflicting rules and current revisions.
- Batch save validates all decisions, checks expected revisions and commits rules plus audit entries in one database transaction. A validation or concurrent-edit conflict leaves the entire batch unsaved and preserves browser drafts.
- Existing-file recategorization accepts either an upload or a saved import ID, runs the current resolver, and returns changed/unchanged/unresolved counts with the CSV. It does not incur an AI request unless the user separately chooses AI classification.
- Derived resolution results, if cached, include the manual-rule revision and taxonomy/version identifiers. Changing a rule invalidates affected resolution results; it does not destroy unrelated AI suggestions or metadata.
- The first version can resolve on demand rather than maintaining another cache. Index observation scope/key fields and active rule match fields; use parameterized queries and chunk large key lists.
- If deployed for multiple users, isolate imports, observations, rules, recipient aliases, results and private description caches by authenticated owner/account scope.

## Migration and implementation order

1. Back up the current SQLite database. Add observations, rules and audit tables with a schema version. Preserve every current confirmed mapping as a legacy NAMEN-only rule; preserve AI cache entries separately.
2. Re-import the supplied CSV as observations with original tags, direction and counterparty, without overwriting current manual edits. Preserve original conflicting tags for review. Current cache values cannot by themselves recover their distinctions.
3. Build exact context groups, counts, the four-column table, searchable category picker and single atomic save. Migrate drafts from description text to stable group IDs.
4. Use the shared resolver for group edits and recategorization. Add preview, Undo and transaction exceptions.
5. Add similarity suggestions, explicit aliases and broadened rules with previews. Treat mixed historical tags as a reason for review, not proof of a correct category.

Acceptance checks: `PLAČILO` can have distinct tags per direction/counterparty; editing one group does not affect its neighbors; repeated merchant rows receive one decision; raw incoming/outgoing directions remain unchanged; missing counterparty does not match every counterparty; original conflicting tags remain visible; tag edits survive filtering; repeated identical file uploads do not inflate counts; concurrent saves cannot silently overwrite; Undo restores earlier choices; older CSVs resolve with current rules; and the AI payload contains only NAMEN transaction data.
