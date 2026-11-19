# Ledger-backed review design

## Product direction

CSV is an input format used only during upload. After a successful upload, saved
ledger transactions are the source for Review, View and Dashboard. Review must
not depend on CSV observation records or require another upload. Upload may
resolve tags from saved decisions/cache and optionally call AI for uncovered
NAMEN descriptions, persisting the resulting tags. Manual review saves and Undo make no AI calls. Review also offers an explicit
Try AI tagging action for untagged transactions in selected groups, or groups
on the current page. It resolves saved decisions/cache first, then sends only
uncovered NAMEN descriptions to OpenAI. Confirmed Unknown and valid cached AI
Unknown remain covered decisions. The upload toggle continues to control AI
use during upload.

This direction replaces the separate CSV-based review workflow in the web UI.
It does not authorize deleting legacy decisions, observations or history, or
breaking existing API clients. Internal import hashes and links remain for
idempotent uploads and explicit duplicate resolution; they are not review UI
concepts. The implementation is prepared in the working copy; README.md describes its behavior. Its migrations (through `tags_005.sql`) have been applied to the owner's real database.

## One review table

Replace the CSV observation table and the separate account-transfer panel with
one ledger-backed Review transaction tags table. Remove the file selector,
filenames, CSV row references and Confirm reviewed categories upload from Review.

- Display saved transactions grouped by the existing normalized NAMEN,
  direction and counterparty context. Missing counterparties remain distinct;
  no fuzzy matching, aliases or description-only transfer inference is added.
- Counts refer to distinct saved transactions, regardless of how many imports
  reference them. Display the affected transaction count alongside group edits.
- Show category and Between my own accounts as separate editable values.
  Transfer status remains backed by transactions.is_internal_transfer, not a
  category label. Category choices are saved as reusable exact-context decisions
  in tag memory; transfer status remains an independent per-transaction decision.
  Group values can be Mixed.
- Expand groups to inspect actual transactions using date, amount, account,
  counterparty, category and transfer status. Allow individual transfer edits;
  category edits apply to the exact context group.
- Support shared transaction search/sort/type controls, account/date/category filters and bounded pagination. Search finds original descriptions, custom member names and counterparties. Group ordering defaults to the existing needs-review/count order, with optional member-date extrema and signed-member-amount extrema sorts. Expanded member lists have their own server-side search/sort and retain the group’s fixed direction; filters never narrow the save scope.
  Keep Needs review and All transactions. Mixed values are not inherently errors.
- Retain drafts and selected transaction identities across filtering, failed
  requests and navigation. One Save changes action commits the explicit batch;
  show affected counts before saving. Offer revision-safe Undo after success.
- Review saves must update stored ledger tags and transfer status immediately,
  so View and Dashboard agree without Apply saved tags or another CSV upload.

## Scope of decisions

Category tagging always resolves through reusable tag memory. Review category
edits update the existing exact normalized NAMEN + direction + counterparty human
decision, then refresh affected saved ledger assignments without AI. The same
saved decision applies on future imports. Do not implement category review as
transaction-specific overrides or require an additional action to make a manual
category choice reusable. Existing exact and broad human decisions and compatible
AI suggestions remain eligible under the existing precedence rules, including
confirmed Unknown blocking AI fallback. Existing stored transaction overrides
must remain preserved and respected; this proposal does not create new ones.

The transaction_tags table remains a persisted effective-assignment snapshot,
not the authoritative manual category decision. A manual review save and Undo
must synchronize affected assignments with current tag memory so the ledger and
dashboard agree immediately. Define and check revisions for the reusable rule
and its affected saved scope before committing a batch.

Transfer group edits change the explicitly previewed saved transactions. They
do not create a new transfer rule or alter other transactions that happen to
share a category. Selecting a category is a way to find and select transactions,
not an instruction to exclude that category from totals.

Transfer flags remain independent of categories and apply in either direction.
Keep original directions, amounts, counterparties and accounts unchanged. Only
explicit own-account flags exclude transactions from dashboard totals/charts.

## Combined persistence and approval boundary

The immutable `tags_003.sql` establishes combined manual-review history. The additive `tags_004.sql` upgrades existing history without changing the applied artifact or its recorded checksum, preserving all entries while adding explicit taxonomy scope and stable category identity:

- ledger_review_batches: batch ID, trusted owner scope, taxonomy ID, creation
  time and whether the batch has been undone.
- ledger_review_changes: batch/owner/account/transaction references, which
  decisions were edited, previous/new exact-context category rule and review
  state, previous/new transfer flag, and the revisions needed to validate saves
  and Undo. Record reusable-rule changes once per context, with links to affected
  transactions. The rule history preserves its previous stable category ID as
  well as its original label, so Undo preserves identity after a category rename.
  Rule and transaction revisions protect both scopes.

Store a separate transfer change per affected transaction. Save reusable category rules, effective tags,
transfer markers, their existing transfer history when applicable, and the new
batch history in one SQLite transaction. Validate the complete selection,
current taxonomy and expected decision revisions before any write. A stale
transaction, changed group membership or invalid selection rejects the whole
batch rather than silently changing its scope. Undo validates every affected
current decision and applies atomically without overwriting newer decisions.

Add ledger-specific review endpoints and checked frontend schemas. Preserve the
legacy CSV APIs and historical review tables for compatibility and data
preservation, while removing their web Review entry points. Do not reconstruct
ledger transactions from incomplete historical CSV observations.

## Verification and rollout

Use synthetic imports and disposable databases. Verify deduplicated group
counts, mixed category/transfer groups, one-transaction exceptions, batch
atomicity, stale-revision and membership conflicts, safe Undo, preserved human
Unknown decisions and draft retention. Test the complete upload/tag/review/
dashboard workflow with a stub AI provider, including AI-disabled uploads and
classification failures after successful ingestion. Verify no filenames or CSV
row references appear in Review and no provider calls occur during manual review saves or Undo; explicit AI tagging
uses bounded calls, preserves drafts and reports success/errors with validated
provider results and safe diagnostics.

Run backend, frontend and browser checks and inspect desktop/mobile interactions.
Test migration preservation of existing ledger data, tags, transfer markers,
legacy confirmed rules and Undo history. Obtain separate approval before
applying the new migration to real data, then take a consistent backup and
verify restoration on a disposable copy first.
