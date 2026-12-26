// Additive ledger transport. The existing CSV/review client remains compatible.
function field(value: unknown, key: string): unknown {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Invalid ledger response.")
  }
  return Reflect.get(value, key)
}
function text(value: unknown): string {
  if (typeof value !== "string") throw new Error("Invalid ledger text.")
  return value
}
function nullableText(value: unknown): string | null {
  return value === null ? null : text(value)
}
function count(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new Error("Invalid ledger count.")
  }
  return value
}
// Added later than the other counts; an older backend omits it.
function skippedDeleted(value: unknown): number {
  return value === undefined ? 0 : count(value)
}
function flag(value: unknown): boolean {
  if (typeof value !== "boolean") throw new Error("Invalid ledger flag.")
  return value
}
function list<T>(value: unknown, parse: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new Error("Invalid ledger list.")
  return value.map((item: unknown) => parse(item))
}
function choice<T extends string>(value: unknown, options: readonly T[]): T {
  const found = options.find((option) => option === value)
  if (found === undefined) throw new Error("Invalid ledger state.")
  return found
}
function money(value: unknown): string {
  const amount = text(value)
  if (!/^-?\d+\.\d{2}$/.test(amount)) throw new Error("Invalid ledger amount.")
  return amount
}

export function parseImportStatus(value: unknown) {
  return {
    id: text(field(value, "id")),
    account_id: text(field(value, "account_id")),
    status: choice(field(value, "status"), ["completed", "needs_review"]),
    row_count: count(field(value, "row_count")),
    created_at: text(field(value, "created_at")),
    taxonomy_id: text(field(value, "taxonomy_id")),
    taxonomy_version_id: text(field(value, "taxonomy_version_id")),
    taxonomy_revision: count(field(value, "taxonomy_revision")),
    covered_count: count(field(value, "covered_count")),
    pending_count: count(field(value, "pending_count")),
    unknown_count: count(field(value, "unknown_count")),
    reviewed_count: count(field(value, "reviewed_count")),
    classification_status: choice(field(value, "classification_status"), [
      "completed",
      "partial",
      "pending",
    ]),
  }
}
function parseProviderResponse(value: unknown) {
  return {
    status: choice(field(value, "status"), ["success", "error"]),
    model: text(field(value, "model")),
    response_id: nullableText(field(value, "response_id")),
    request_id: nullableText(field(value, "request_id")),
    http_status:
      field(value, "http_status") === null
        ? null
        : count(field(value, "http_status")),
    error_type: nullableText(field(value, "error_type")),
    error: nullableText(field(value, "error")),
    items: list(field(value, "items"), (item) => ({
      id: text(field(item, "id")),
      namen: text(field(item, "namen")),
      category: text(field(item, "category")),
    })),
  }
}
function parseClassification(value: unknown) {
  if (value === null) return null
  return {
    status: choice(field(value, "status"), [
      "completed",
      "partial",
      "failed",
      "taxonomy_changed",
      "conflict",
    ]),
    api_calls: count(field(value, "api_calls")),
    input_tokens: count(field(value, "input_tokens")),
    output_tokens: count(field(value, "output_tokens")),
    descriptions_sent: count(field(value, "descriptions_sent")),
    estimated_cost_usd: nullableText(field(value, "estimated_cost_usd")),
    error: nullableText(field(value, "error")),
    provider_responses:
      field(value, "provider_responses") === undefined
        ? []
        : list(field(value, "provider_responses"), parseProviderResponse),
  }
}
export function parseUpload(value: unknown) {
  const imported = field(value, "imported")
  const status = field(value, "status")
  return {
    imported: {
      status: choice(field(imported, "status"), ["completed", "needs_review"]),
      import_id: nullableText(field(imported, "import_id")),
      row_count: count(field(imported, "row_count")),
      inserted_count: count(field(imported, "inserted_count")),
      reused_count: count(field(imported, "reused_count")),
      skipped_deleted_count: skippedDeleted(
        field(imported, "skipped_deleted_count")
      ),
      already_imported: flag(field(imported, "already_imported")),
      account_id: nullableText(field(imported, "account_id")),
      account_created: flag(field(imported, "account_created")),
      conflicts: list(field(imported, "conflicts"), (item) => ({
        row_number: count(field(item, "row_number")),
        transaction_ids: list(field(item, "transaction_ids"), text),
      })),
    },
    status: status === null ? null : parseImportStatus(status),
    classification: parseClassification(field(value, "classification")),
  }
}
export function parseHistory(value: unknown) {
  return {
    total: count(field(value, "total")),
    limit: count(field(value, "limit")),
    offset: count(field(value, "offset")),
    entries: list(field(value, "entries"), (row) => {
      const tag = field(row, "tag")
      return {
        id: text(field(row, "id")),
        account_id: text(field(row, "account_id")),
        account_number: nullableText(field(row, "account_number")),
        transaction_date: nullableText(field(row, "transaction_date")),
        booking_date: nullableText(field(row, "booking_date")),
        direction: choice(field(row, "direction"), ["income", "expense"]),
        amount: money(field(row, "amount")),
        currency: choice(field(row, "currency"), ["EUR"]),
        // Added later; an older backend has no returns, so everything counts.
        returned_amount:
          field(row, "returned_amount") === undefined
            ? "0.00"
            : magnitude(field(row, "returned_amount")),
        net_amount: money(
          field(row, "net_amount") === undefined
            ? field(row, "amount")
            : field(row, "net_amount")
        ),
        returns_revision:
          field(row, "returns_revision") === undefined
            ? 0
            : count(field(row, "returns_revision")),
        namen: text(field(row, "namen")),
        display_name:
          field(row, "display_name") === undefined
            ? null
            : nullableText(field(row, "display_name")),
        source:
          field(row, "source") === undefined
            ? ("imported" as const)
            : choice(field(row, "source"), ["imported", "manual"]),
        name_revision:
          field(row, "name_revision") === undefined
            ? 0
            : count(field(row, "name_revision")),
        counterparty: nullableText(field(row, "counterparty")),
        tag_stale: flag(field(row, "tag_stale")),
        is_internal_transfer:
          field(row, "is_internal_transfer") === undefined
            ? false
            : flag(field(row, "is_internal_transfer")),
        transfer_revision:
          field(row, "transfer_revision") === undefined
            ? 0
            : count(field(row, "transfer_revision")),
        tag:
          tag === null
            ? null
            : {
                category_id: text(field(tag, "category_id")),
                category_name: text(field(tag, "category_name")),
                source: choice(field(tag, "source"), [
                  "override",
                  "exact_rule",
                  "description_rule",
                  "ai",
                  "unknown",
                ]),
                reviewed: flag(field(tag, "reviewed")),
                revision: count(field(tag, "revision")),
              },
      }
    }),
  }
}
function magnitude(value: unknown): string {
  const amount = money(value)
  if (amount.startsWith("-")) throw new Error("Invalid dashboard amount.")
  return amount
}
export function parseDashboard(value: unknown) {
  return {
    transactions: parseHistory(field(value, "transactions")),
    income: magnitude(field(value, "income")),
    expenses: magnitude(field(value, "expenses")),
    currency: choice(field(value, "currency"), ["EUR"]),
    returned_count:
      field(value, "returned_count") === undefined
        ? 0
        : count(field(value, "returned_count")),
    categories: list(field(value, "categories"), (item) => ({
      category_id: nullableText(field(item, "category_id")),
      category_name: text(field(item, "category_name")),
      direction: choice(field(item, "direction"), ["income", "expense"]),
      amount: magnitude(field(item, "amount")),
      count: count(field(item, "count")),
    })),
  }
}
export type LedgerDashboard = ReturnType<typeof parseDashboard>
export type TransactionSort =
  "date_desc" | "date_asc" | "amount_desc" | "amount_asc"
export type ReviewSort = TransactionSort | "group_size"
export type TransactionSource = "imported" | "manual"
export interface DashboardOptions {
  direction?: "income" | "expense"
  date_from?: string
  date_to?: string
  search?: string
  category_id?: string
  untagged?: boolean
  source?: TransactionSource
  sort?: TransactionSort
  limit?: number
  offset?: number
  /** List fully returned purchases instead of the ones that still count. */
  returned_only?: boolean
  /** Exact merchant name, ignoring case and extra spaces. */
  counterparty?: string
}
export function ledgerDashboard(options: DashboardOptions = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined) query.set(key, String(value))
  }
  return request(`/dashboard?${query}`, parseDashboard)
}
function parseContext(value: unknown) {
  return {
    default_account_id: text(field(value, "default_account_id")),
    default_taxonomy_id: text(field(value, "default_taxonomy_id")),
    accounts: list(field(value, "accounts"), (item) => ({
      id: text(field(item, "id")),
      name: text(field(item, "name")),
      currency: text(field(item, "currency")),
      account_number: nullableText(field(item, "account_number")),
    })),
    taxonomies: list(field(value, "taxonomies"), (item) => ({
      id: text(field(item, "id")),
      taxonomy_id: text(field(item, "taxonomy_id")),
      revision: count(field(item, "revision")),
      fingerprint: text(field(item, "fingerprint")),
      categories: list(field(item, "categories"), (category) => {
        const definition = field(category, "definition")
        return {
          id: text(field(category, "id")),
          definition: {
            name: text(field(definition, "name")),
            description: text(field(definition, "description")),
            examples: list(field(definition, "examples"), text),
          },
        }
      }),
    })),
  }
}
export type LedgerContext = ReturnType<typeof parseContext>
export type LedgerImportStatus = ReturnType<typeof parseImportStatus>
export type LedgerUpload = ReturnType<typeof parseUpload>
export type LedgerHistory = ReturnType<typeof parseHistory>
export type LedgerTransaction = LedgerHistory["entries"][number]
export type LedgerClassification = NonNullable<LedgerUpload["classification"]>
export interface DuplicateDecision {
  row_number: number
  transaction_id: string | null
}
export interface ClassificationOptions {
  taxonomy_id?: string
  classify?: boolean
  max_batches?: number
}
export interface UploadOptions extends ClassificationOptions {
  account_id?: string
  /** Pick or create the account from the file's account number. */
  detect_account?: boolean
  decisions?: DuplicateDecision[]
}
export interface HistoryOptions {
  transaction_id?: string[]
  taxonomy_id?: string
  account_id?: string
  import_id?: string
  date_from?: string
  date_to?: string
  direction?: "income" | "expense"
  // Matches any selected category; combined with `untagged` by OR.
  category_id?: string[]
  untagged?: boolean
  source?: TransactionSource
  search?: string
  sort?: TransactionSort
  limit?: number
  offset?: number
}

function percent(value: unknown): string | null {
  if (value === null) return null
  const rate = text(value)
  if (!/^-?\d+\.\d$/.test(rate)) throw new Error("Invalid insights percentage.")
  return rate
}
function month(value: unknown): string {
  const name = text(value)
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(name)) {
    throw new Error("Invalid insights month.")
  }
  return name
}
function parseInsightSummary(value: unknown) {
  if (value === null) return null
  return {
    months: count(field(value, "months")),
    average_expenses: magnitude(field(value, "average_expenses")),
    net: money(field(value, "net")),
    savings_rate: percent(field(value, "savings_rate")),
  }
}
function parseInsightChange(value: unknown) {
  if (value === null) return null
  return {
    month: month(field(value, "month")),
    partial: flag(field(value, "partial")),
    baseline_months: list(field(value, "baseline_months"), month),
    options: list(field(value, "options"), month),
    current: magnitude(field(value, "current")),
    average: magnitude(field(value, "average")),
    difference: money(field(value, "difference")),
    categories: list(field(value, "categories"), (item) => ({
      category_id: nullableText(field(item, "category_id")),
      category_name: text(field(item, "category_name")),
      current: magnitude(field(item, "current")),
      average: magnitude(field(item, "average")),
      difference: money(field(item, "difference")),
    })),
  }
}
export function parseInsights(value: unknown) {
  const months = list(field(value, "months"), (item) => ({
    month: month(field(item, "month")),
    income: magnitude(field(item, "income")),
    expenses: magnitude(field(item, "expenses")),
    net: money(field(item, "net")),
    partial: flag(field(item, "partial")),
    has_data: flag(field(item, "has_data")),
  }))
  return {
    currency: choice(field(value, "currency"), ["EUR"]),
    data_from: nullableText(field(value, "data_from")),
    data_to: nullableText(field(value, "data_to")),
    undated_count: count(field(value, "undated_count")),
    months,
    current: parseInsightSummary(field(value, "current")),
    previous: parseInsightSummary(field(value, "previous")),
    categories: list(field(value, "categories"), (item) => {
      const amounts = list(field(item, "amounts"), magnitude)
      if (amounts.length !== months.length) {
        throw new Error("Invalid insights category months.")
      }
      return {
        category_id: nullableText(field(item, "category_id")),
        category_name: text(field(item, "category_name")),
        total: magnitude(field(item, "total")),
        amounts,
      }
    }),
    change: parseInsightChange(field(value, "change")),
    untagged: magnitude(field(value, "untagged")),
    untagged_share: percent(field(value, "untagged_share")),
    merchants: list(field(value, "merchants"), (item) => ({
      name: text(field(item, "name")),
      amount: magnitude(field(item, "amount")),
      count: count(field(item, "count")),
      average: magnitude(field(item, "average")),
    })),
    unattributed_amount: magnitude(field(value, "unattributed_amount")),
    unattributed_count: count(field(value, "unattributed_count")),
    largest: parseHistory({
      total: 0,
      limit: 0,
      offset: 0,
      entries: field(value, "largest"),
    }).entries,
  }
}
export type LedgerInsights = ReturnType<typeof parseInsights>
export type InsightPeriod = "3" | "6" | "12" | "all"
export function ledgerInsights(period: InsightPeriod, month?: string) {
  const query = new URLSearchParams({ period })
  if (month) query.set("month", month)
  return request(`/insights?${query}`, parseInsights)
}
async function request<T>(
  path: string,
  parse: (value: unknown) => T,
  init?: RequestInit,
  allowDuplicateReview = false
): Promise<T> {
  const response = await fetch(`/api/ledger${path}`, init)
  const value: unknown = await response.json().catch(() => null)
  if (
    !response.ok &&
    !(
      allowDuplicateReview &&
      response.status === 409 &&
      field(value, "imported") !== undefined
    )
  ) {
    const detail =
      value && typeof value === "object" ? field(value, "detail") : null
    throw new Error(
      typeof detail === "string"
        ? detail
        : `Request failed (${response.status}).`
    )
  }
  return parse(value)
}
export function ledgerContext() {
  return request("/context", parseContext)
}
export function uploadLedger(file: File, options: UploadOptions = {}) {
  const form = new FormData()
  form.set("file", file)
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined)
      form.set(key, key === "decisions" ? JSON.stringify(value) : String(value))
  }
  return request("/imports", parseUpload, { method: "POST", body: form }, true)
}
export function ledgerImportStatus(id: string, taxonomyId?: string) {
  const query =
    taxonomyId === undefined
      ? ""
      : `?${new URLSearchParams({ taxonomy_id: taxonomyId })}`
  return request(
    `/imports/${encodeURIComponent(id)}${query}`,
    parseImportStatus
  )
}
export function classifyLedgerImport(
  id: string,
  options: ClassificationOptions = {}
) {
  return request(
    `/imports/${encodeURIComponent(id)}/classify`,
    (value) => ({
      status: parseImportStatus(field(value, "status")),
      classification: parseClassification(field(value, "classification")),
    }),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(options),
    }
  )
}
export function ledgerHistory(options: HistoryOptions = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options)) {
    if (Array.isArray(value)) value.forEach((id) => query.append(key, id))
    else if (value !== undefined) query.set(key, String(value))
  }
  return request(`/transactions?${query}`, parseHistory)
}

export async function ledgerCandidates(
  ids: string[]
): Promise<LedgerTransaction[]> {
  const unique = [...new Set(ids)]
  const entries: LedgerTransaction[] = []
  // Short pages keep URL lengths and server work bounded without loading full history.
  for (let offset = 0; offset < unique.length; offset += 100) {
    const page = await ledgerHistory({
      transaction_id: unique.slice(offset, offset + 100),
      limit: 100,
    })
    entries.push(...page.entries)
  }
  return entries
}

export interface ManualContext {
  namen: string
  direction: "income" | "expense"
  counterparty: string | null
}
export interface ManualTransaction extends ManualContext {
  // Client-generated, so repeating a request cannot add a second copy.
  id: string
  account_id: string
  date: string
  amount: string
  category_id: string | null
  is_internal_transfer: boolean
  context_revision: string | null
}
const jsonPost = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
})
export function previewLedgerTransaction(context: ManualContext) {
  return request(
    "/transactions/preview",
    (value) => ({
      count: count(field(value, "count")),
      category: nullableText(field(value, "category")),
      revision: nullableText(field(value, "revision")),
    }),
    jsonPost(context)
  )
}
export function addLedgerTransaction(entry: ManualTransaction) {
  return request(
    "/transactions",
    (value) => ({ id: text(field(value, "id")) }),
    jsonPost(entry)
  )
}
export function deleteLedgerTransaction(id: string) {
  return request(`/transactions/${encodeURIComponent(id)}`, () => undefined, {
    method: "DELETE",
  })
}

export function renameLedgerTransaction(
  id: string,
  name: string | null,
  revision: number
) {
  return request(
    `/transactions/${encodeURIComponent(id)}/name`,
    (value) => ({
      transaction_id: text(field(value, "transaction_id")),
      display_name: nullableText(field(value, "display_name")),
      name_revision: count(field(value, "name_revision")),
    }),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ display_name: name, expected_revision: revision }),
    }
  )
}

function parseTransferChange(value: unknown) {
  return {
    batch_id: nullableText(field(value, "batch_id")),
    transaction_id: text(field(value, "transaction_id")),
    is_internal_transfer: flag(field(value, "is_internal_transfer")),
    transfer_revision: count(field(value, "transfer_revision")),
  }
}
export function setLedgerTransfer(
  id: string,
  value: boolean,
  revision: number
) {
  return request(
    `/transactions/${encodeURIComponent(id)}/transfer`,
    parseTransferChange,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        is_internal_transfer: value,
        expected_revision: revision,
      }),
    }
  )
}
export function undoLedgerTransfer(batchId: string) {
  return request(
    `/transfer-changes/${encodeURIComponent(batchId)}/undo`,
    parseTransferChange,
    {
      method: "POST",
    }
  )
}

function parseLedgerReviewGroup(row: unknown) {
  return {
    id: text(field(row, "id")),
    namen: text(field(row, "namen")),
    direction: choice(field(row, "direction"), ["income", "expense"]),
    counterparty: nullableText(field(row, "counterparty")),
    category: nullableText(field(row, "category")),
    transfer:
      field(row, "transfer") === null ? null : flag(field(row, "transfer")),
    reviewed: flag(field(row, "reviewed")),
    needs_review: flag(field(row, "needs_review")),
    accepted_from_ai: flag(field(row, "accepted_from_ai")),
    untagged_count:
      field(row, "untagged_count") === undefined
        ? 0
        : count(field(row, "untagged_count")),
    count: count(field(row, "count")),
    revision: text(field(row, "revision")),
  }
}

export function parseLedgerReview(value: unknown) {
  return {
    total: count(field(value, "total")),
    limit: count(field(value, "limit")),
    offset: count(field(value, "offset")),
    categories: list(field(value, "categories"), text),
    taxonomy_version: text(field(value, "taxonomy_version")),
    accounts: list(field(value, "accounts"), (account) => ({
      id: text(field(account, "id")),
      name: text(field(account, "name")),
      currency: choice(field(account, "currency"), ["EUR"]),
      account_number: nullableText(field(account, "account_number")),
    })),
    entries: list(field(value, "entries"), parseLedgerReviewGroup),
  }
}
export type LedgerReviewPage = ReturnType<typeof parseLedgerReview>
export type LedgerReviewGroup = LedgerReviewPage["entries"][number]
export interface LedgerReviewEdit {
  id: string
  revision: string
  category?: string
  transfer?: boolean
  transfers?: { transaction_id: string; value: boolean }[]
}
export function ledgerReviewGroups(
  options: {
    search?: string
    direction?: string
    category?: string
    needs_review?: boolean
    unreviewed?: boolean
    import_id?: string
    account_id?: string
    date_from?: string
    date_to?: string
    offset?: number
    sort?: ReviewSort
    source?: string
  } = {}
) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined && value !== "") query.set(key, String(value))
  }
  return request(`/review/groups?${query}`, parseLedgerReview)
}
export function parseReviewTagging(value: unknown) {
  const classification = parseClassification(field(value, "classification"))
  if (!classification) throw new Error("Missing tagging result.")
  return {
    selected_count: count(field(value, "selected_count")),
    pending_count: count(field(value, "pending_count")),
    classification,
  }
}
export function classifyLedgerReview(
  taxonomyVersion: string,
  groupIds: string[]
) {
  return request("/review/classify", parseReviewTagging, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      taxonomy_version: taxonomyVersion,
      group_ids: groupIds,
      max_batches: 4,
    }),
  })
}
export function ledgerReviewMembers(
  id: string,
  offset = 0,
  options: {
    search?: string
    sort?: TransactionSort
    source?: TransactionSource
  } = {}
) {
  const query = new URLSearchParams({ limit: "25", offset: String(offset) })
  if (options.search) query.set("search", options.search)
  if (options.sort) query.set("sort", options.sort)
  if (options.source) query.set("source", options.source)
  return request(
    `/review/groups/${encodeURIComponent(id)}/transactions?${query}`,
    parseHistory
  )
}
function parseReviewSaved(value: unknown) {
  return {
    batch_id: text(field(value, "batch_id")),
    saved: count(field(value, "saved")),
  }
}
export function saveLedgerReview(
  taxonomyVersion: string,
  edits: LedgerReviewEdit[]
) {
  return request("/review/changes", parseReviewSaved, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ taxonomy_version: taxonomyVersion, edits }),
  })
}
export function parseAcceptPreview(value: unknown) {
  return {
    groups: count(field(value, "groups")),
    transactions: count(field(value, "transactions")),
    left_for_review: count(field(value, "left_for_review")),
    digest: text(field(value, "digest")),
    taxonomy_version: text(field(value, "taxonomy_version")),
    categories: list(field(value, "categories"), (item) => ({
      category: text(field(item, "category")),
      groups: count(field(item, "groups")),
      transactions: count(field(item, "transactions")),
    })),
  }
}
export type LedgerAcceptPreview = ReturnType<typeof parseAcceptPreview>
export function ledgerAcceptPreview(importId: string) {
  return request(
    `/review/accept-preview?${new URLSearchParams({ import_id: importId })}`,
    parseAcceptPreview
  )
}
export function acceptLedgerSuggestions(
  importId: string,
  preview: LedgerAcceptPreview
) {
  return request("/review/accept", parseReviewSaved, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      taxonomy_version: preview.taxonomy_version,
      import_id: importId,
      digest: preview.digest,
    }),
  })
}
export function undoLedgerReview(id: string) {
  return request(
    `/review/changes/${encodeURIComponent(id)}/undo`,
    parseReviewSaved,
    { method: "POST" }
  )
}

export function ledgerCategoryContext(id: string) {
  return request(
    `/transactions/${encodeURIComponent(id)}/category-context`,
    (value) => ({
      group: parseLedgerReviewGroup(field(value, "group")),
      categories: list(field(value, "categories"), text),
      taxonomy_version: text(field(value, "taxonomy_version")),
    })
  )
}
export type LedgerCategoryContext = Awaited<
  ReturnType<typeof ledgerCategoryContext>
>

function parseCategory(value: unknown) {
  const color = text(field(value, "color"))
  if (!/^#[0-9a-f]{6}$/.test(color)) throw new Error("Invalid category color.")
  return {
    id: text(field(value, "id")),
    name: text(field(value, "name")),
    description: text(field(value, "description")),
    examples: list(field(value, "examples"), text),
    color,
    transaction_count: count(field(value, "transaction_count")),
  }
}
export function parseTaxonomy(value: unknown) {
  return {
    taxonomy_id: text(field(value, "taxonomy_id")),
    version_id: text(field(value, "version_id")),
    revision: count(field(value, "revision")),
    categories: list(field(value, "categories"), parseCategory),
  }
}
export type LedgerTaxonomy = ReturnType<typeof parseTaxonomy>
export type LedgerCategory = LedgerTaxonomy["categories"][number]

export function ledgerTaxonomy() {
  return request("/taxonomy", parseTaxonomy)
}

export interface LedgerCategoryInput {
  id: string | null
  name: string
  description: string
  examples: string[]
  color: string | null
}
function parseTaxonomyEdit(value: unknown) {
  return {
    taxonomy: parseTaxonomy(field(value, "taxonomy")),
    changed: flag(field(value, "changed")),
    added: list(field(value, "added"), text),
    removed: list(field(value, "removed"), (item) => ({
      id: text(field(item, "id")),
      name: text(field(item, "name")),
      transaction_count: count(field(item, "transaction_count")),
    })),
    cleared_decisions: count(field(value, "cleared_decisions")),
  }
}
export type LedgerTaxonomyEdit = ReturnType<typeof parseTaxonomyEdit>

export function saveLedgerTaxonomy(
  revision: number,
  categories: readonly LedgerCategoryInput[]
) {
  return request("/taxonomy", parseTaxonomyEdit, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_revision: revision, categories }),
  })
}

export type RetagScope = "all" | "unknown"
export function ledgerRetagPreview(scope: RetagScope) {
  return request(
    `/taxonomy/retag-preview?${new URLSearchParams({ scope })}`,
    (value) => ({
      scope: choice(field(value, "scope"), ["all", "unknown"] as const),
      transactions: count(field(value, "transactions")),
      descriptions: count(field(value, "descriptions")),
      estimated_api_calls: count(field(value, "estimated_api_calls")),
    })
  )
}
export function runLedgerRetag(version: string, scope: RetagScope) {
  return request("/taxonomy/retag", parseReviewTagging, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      taxonomy_version: version,
      scope,
      max_batches: 4,
    }),
  })
}

function parseReturnSource(value: unknown) {
  return {
    transaction_id: text(field(value, "transaction_id")),
    transaction_date: nullableText(field(value, "transaction_date")),
    namen: text(field(value, "namen")),
    display_name: nullableText(field(value, "display_name")),
    counterparty: nullableText(field(value, "counterparty")),
    amount: money(field(value, "amount")),
    available: magnitude(field(value, "available")),
  }
}
export function parseReturns(value: unknown) {
  return {
    transaction_id: text(field(value, "transaction_id")),
    amount: money(field(value, "amount")),
    returned_amount: magnitude(field(value, "returned_amount")),
    remaining_amount: magnitude(field(value, "remaining_amount")),
    returns_revision: count(field(value, "returns_revision")),
    returns: list(field(value, "returns"), (item) => {
      const source = field(item, "source")
      return {
        id: text(field(item, "id")),
        amount: magnitude(field(item, "amount")),
        source: source === null ? null : parseReturnSource(source),
      }
    }),
  }
}
export type LedgerReturns = ReturnType<typeof parseReturns>
export type ReturnSource = ReturnType<typeof parseReturnSource>
const returnsPath = (id: string) =>
  `/transactions/${encodeURIComponent(id)}/returns`
export function ledgerReturns(id: string) {
  return request(returnsPath(id), parseReturns)
}
export function ledgerReturnCandidates(
  id: string,
  options: { search?: string; limit?: number; offset?: number } = {}
) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined) query.set(key, String(value))
  }
  return request(
    `/transactions/${encodeURIComponent(id)}/return-candidates?${query}`,
    (value) => ({
      total: count(field(value, "total")),
      limit: count(field(value, "limit")),
      offset: count(field(value, "offset")),
      entries: list(field(value, "entries"), parseReturnSource),
    })
  )
}
export function addLedgerReturn(
  id: string,
  entry: {
    amount: string
    return_transaction_id: string | null
    expected_revision: number
  }
) {
  return request(returnsPath(id), parseReturns, jsonPost(entry))
}
export function removeLedgerReturn(
  id: string,
  returnId: string,
  revision: number
) {
  return request(
    `${returnsPath(id)}/${encodeURIComponent(returnId)}?expected_revision=${revision}`,
    parseReturns,
    { method: "DELETE" }
  )
}

function parseRefundTarget(value: unknown) {
  return {
    transaction_id: text(field(value, "transaction_id")),
    transaction_date: nullableText(field(value, "transaction_date")),
    namen: text(field(value, "namen")),
    display_name: nullableText(field(value, "display_name")),
    counterparty: nullableText(field(value, "counterparty")),
    amount: money(field(value, "amount")),
    remaining: magnitude(field(value, "remaining")),
    returns_revision: count(field(value, "returns_revision")),
  }
}
function parseRefunds(value: unknown) {
  return {
    transaction_id: text(field(value, "transaction_id")),
    amount: money(field(value, "amount")),
    used_amount: magnitude(field(value, "used_amount")),
    available_amount: magnitude(field(value, "available_amount")),
    refunds: list(field(value, "refunds"), (item) => ({
      id: text(field(item, "id")),
      amount: magnitude(field(item, "amount")),
      purchase: parseRefundTarget(field(item, "purchase")),
    })),
  }
}
export type LedgerRefunds = ReturnType<typeof parseRefunds>
export type RefundTarget = ReturnType<typeof parseRefundTarget>
export function ledgerRefunds(id: string) {
  return request(
    `/transactions/${encodeURIComponent(id)}/refunds`,
    parseRefunds
  )
}
export function ledgerRefundTargets(
  id: string,
  options: { search?: string; limit?: number; offset?: number } = {}
) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined) query.set(key, String(value))
  }
  return request(
    `/transactions/${encodeURIComponent(id)}/refund-targets?${query}`,
    (value) => ({
      total: count(field(value, "total")),
      limit: count(field(value, "limit")),
      offset: count(field(value, "offset")),
      entries: list(field(value, "entries"), parseRefundTarget),
    })
  )
}
