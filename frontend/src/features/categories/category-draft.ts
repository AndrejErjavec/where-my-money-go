import type { LedgerCategoryInput, LedgerTaxonomy } from "@/lib/ledger-api"

// Categories the app depends on: Unknown is the fallback for every unresolved tag.
export const PROTECTED_CATEGORY = "Unknown"
export const MAX_EXAMPLES = 10

export interface CategoryRow {
  key: string
  id: string | null
  name: string
  description: string
  examples: string
  // null = not chosen yet; the server picks a distinct color on save.
  color: string | null
  transactionCount: number
  deleted: boolean
}

let counter = 0
export function newRowKey() {
  counter += 1
  return `new-${counter}`
}

export function rowsFromTaxonomy(taxonomy: LedgerTaxonomy): CategoryRow[] {
  return taxonomy.categories.map((category) => ({
    key: category.id,
    id: category.id,
    name: category.name,
    description: category.description,
    examples: category.examples.join(", "),
    color: category.color,
    transactionCount: category.transaction_count,
    deleted: false,
  }))
}

export function newRow(): CategoryRow {
  return {
    key: newRowKey(),
    id: null,
    name: "",
    description: "",
    examples: "",
    color: null,
    transactionCount: 0,
    deleted: false,
  }
}

export function parseExamples(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean)
}

// A just-added row the user has not typed into yet; it is ignored, not an error.
export function isBlankNew(row: CategoryRow) {
  return (
    row.id === null &&
    !row.name.trim() &&
    !row.description.trim() &&
    !row.examples.trim()
  )
}

export function isProtected(row: CategoryRow) {
  return row.id !== null && row.name === PROTECTED_CATEGORY
}

// Feedback only; the backend validates again.
export function validateRows(rows: readonly CategoryRow[]) {
  const errors = new Map<string, string>()
  const seen = new Map<string, string>()
  for (const row of rows) {
    if (row.deleted || isBlankNew(row)) continue
    const name = row.name.trim()
    if (!name) errors.set(row.key, "Enter a name.")
    else if (name.length > 80)
      errors.set(row.key, "Names can have at most 80 characters.")
    else if (seen.has(name.toLowerCase()))
      errors.set(row.key, `"${name}" is already used by another category.`)
    else if (!row.description.trim())
      errors.set(row.key, "Describe what belongs in this category.")
    else if (parseExamples(row.examples).length > MAX_EXAMPLES)
      errors.set(row.key, `Use at most ${MAX_EXAMPLES} examples.`)
    seen.set(name.toLowerCase(), row.key)
  }
  return errors
}

export type RowStatus = "unchanged" | "new" | "edited" | "deleted"

export function rowStatus(
  row: CategoryRow,
  base: ReadonlyMap<string, CategoryRow>
): RowStatus {
  if (row.deleted) return "deleted"
  const original = base.get(row.key)
  if (!original) return "new"
  return row.name !== original.name ||
    row.description !== original.description ||
    row.examples !== original.examples ||
    row.color !== original.color
    ? "edited"
    : "unchanged"
}

export function baseByKey(base: readonly CategoryRow[]) {
  return new Map(base.map((row) => [row.key, row]))
}

// Number of categories with an unsaved change; blank new rows do not count.
export function changeCount(
  rows: readonly CategoryRow[],
  base: readonly CategoryRow[]
) {
  const lookup = baseByKey(base)
  return rows.filter(
    (row) => !isBlankNew(row) && rowStatus(row, lookup) !== "unchanged"
  ).length
}

export function isDirty(
  rows: readonly CategoryRow[],
  base: readonly CategoryRow[]
) {
  return changeCount(rows, base) > 0
}

export function filterRows(rows: readonly CategoryRow[], query: string) {
  const needle = query.trim().toLowerCase()
  if (!needle) return [...rows]
  return rows.filter((row) => row.name.toLowerCase().includes(needle))
}

export type RowSort = "name" | "count"

// Display order only; the saved order always follows the stored taxonomy.
export function sortRows(rows: readonly CategoryRow[], sort: RowSort) {
  return [...rows].sort((a, b) =>
    sort === "count" && a.transactionCount !== b.transactionCount
      ? b.transactionCount - a.transactionCount
      : a.name.localeCompare(b.name, undefined, { sensitivity: "base" })
  )
}

// Keys of rows that share their color with another kept row.
export function sharedColorKeys(rows: readonly CategoryRow[]) {
  const byColor = new Map<string, string[]>()
  for (const row of rows) {
    if (row.deleted || !row.color) continue
    byColor.set(row.color, [...(byColor.get(row.color) ?? []), row.key])
  }
  return new Set([...byColor.values()].filter((k) => k.length > 1).flat())
}

export function toPayload(rows: readonly CategoryRow[]): LedgerCategoryInput[] {
  return rows
    .filter((row) => !row.deleted && !isBlankNew(row))
    .map((row) => ({
      id: row.id,
      name: row.name.trim(),
      description: row.description.trim(),
      examples: parseExamples(row.examples),
      color: row.color,
    }))
}

export function deletions(rows: readonly CategoryRow[]) {
  return rows.filter((row) => row.deleted && row.id !== null)
}
