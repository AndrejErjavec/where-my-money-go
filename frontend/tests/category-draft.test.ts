import assert from "node:assert/strict"
import test from "node:test"
import {
  baseByKey,
  changeCount,
  deletions,
  filterRows,
  isDirty,
  newRow,
  rowStatus,
  rowsFromTaxonomy,
  sharedColorKeys,
  sortRows,
  toPayload,
  validateRows,
} from "../src/features/categories/category-draft.ts"

const taxonomy = {
  taxonomy_id: "t",
  version_id: "v",
  revision: 3,
  categories: [
    {
      id: "a",
      name: "Groceries",
      description: "Food at home",
      examples: ["SPAR", "Lidl"],
      color: "#22a06b",
      transaction_count: 4,
    },
    {
      id: "u",
      name: "Unknown",
      description: "Unclear",
      examples: [],
      color: "#6b6584",
      transaction_count: 1,
    },
  ],
}

test("a rename keeps the category id and a new row has none", () => {
  const rows = rowsFromTaxonomy(taxonomy)
  rows[0] = { ...rows[0], name: "Food at home" }
  const added = { ...newRow(), name: "Travel", description: "Trips" }
  const payload = toPayload([...rows, added])
  assert.equal(payload[0].id, "a")
  assert.equal(payload[0].name, "Food at home")
  assert.deepEqual(payload[0].examples, ["SPAR", "Lidl"])
  assert.equal(payload[2].id, null)
  assert.equal(payload[2].color, null)
})

test("deleted rows are left out of the payload and counted", () => {
  const rows = rowsFromTaxonomy(taxonomy)
  rows[0] = { ...rows[0], deleted: true }
  assert.deepEqual(
    toPayload(rows).map((row) => row.id),
    ["u"]
  )
  assert.equal(deletions(rows)[0].transactionCount, 4)
})

test("validation flags blanks and case-insensitive duplicates", () => {
  const rows = rowsFromTaxonomy(taxonomy)
  assert.equal(validateRows(rows).size, 0)
  const blank = { ...newRow(), name: "  ", description: "x" }
  const dupe = { ...newRow(), name: "groceries", description: "x" }
  const errors = validateRows([...rows, blank, dupe])
  assert.match(errors.get(blank.key) ?? "", /name/i)
  assert.match(errors.get(dupe.key) ?? "", /already used/)
})

test("dirty tracking ignores untouched rows and sees every edit kind", () => {
  const base = rowsFromTaxonomy(taxonomy)
  assert.equal(isDirty(rowsFromTaxonomy(taxonomy), base), false)
  assert.equal(isDirty([{ ...base[0], color: "#010203" }, base[1]], base), true)
  assert.equal(isDirty([...base, { ...newRow(), name: "Travel" }], base), true)
})

test("shared colors are flagged but do not block saving", () => {
  const rows = rowsFromTaxonomy(taxonomy)
  rows[1] = { ...rows[1], color: rows[0].color }
  assert.deepEqual([...sharedColorKeys(rows)].sort(), ["a", "u"])
  assert.equal(validateRows(rows).size, 0)
})

test("a blank new row is ignored by validation, saving and dirty tracking", () => {
  const base = rowsFromTaxonomy(taxonomy)
  const rows = [...base, newRow()]
  assert.equal(validateRows(rows).size, 0)
  assert.equal(isDirty(rows, base), false)
  assert.equal(toPayload(rows).length, base.length)
})

test("row status distinguishes new, edited, deleted and unchanged", () => {
  const base = rowsFromTaxonomy(taxonomy)
  const lookup = baseByKey(base)
  const rows = [
    { ...base[0], name: "Food" },
    { ...base[1], deleted: true },
    { ...newRow(), name: "Travel", description: "Trips" },
  ]
  assert.deepEqual(
    rows.map((row) => rowStatus(row, lookup)),
    ["edited", "deleted", "new"]
  )
  assert.equal(rowStatus(base[0], lookup), "unchanged")
  assert.equal(changeCount(rows, base), 3)
})

test("search is case-insensitive and sorting only changes display order", () => {
  const rows = rowsFromTaxonomy(taxonomy)
  assert.deepEqual(
    filterRows(rows, "  GROC ").map((r) => r.id),
    ["a"]
  )
  assert.equal(filterRows(rows, "").length, 2)
  assert.deepEqual(
    sortRows(rows, "count").map((r) => r.id),
    ["a", "u"]
  )
  assert.deepEqual(
    sortRows(rows, "name").map((r) => r.id),
    ["a", "u"]
  )
  assert.deepEqual(
    rows.map((r) => r.id),
    ["a", "u"]
  )
})
