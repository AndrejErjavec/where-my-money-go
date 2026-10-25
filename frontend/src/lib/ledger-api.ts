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
      already_imported: flag(field(imported, "already_imported")),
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
        namen: text(field(row, "namen")),
        counterparty: nullableText(field(row, "counterparty")),
        tag_stale: flag(field(row, "tag_stale")),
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
  limit?: number
  offset?: number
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
