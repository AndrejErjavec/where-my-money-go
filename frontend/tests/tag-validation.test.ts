import assert from "node:assert/strict"
import test from "node:test"
import { canonicalCategory, validateDrafts } from "../src/lib/tag-validation.ts"

const categories = [
  "Groceries",
  "Cafés / bars",
  "Food / snacks",
  "Transfers",
  "Unknown",
]

test("five edited tags remain valid with case, accent, whitespace and slash variations", () => {
  const drafts = [
    "groceries",
    " Cafes/bars ",
    "Food/ snacks",
    "TRANSFERS",
    "unknown",
  ].map((category, id) => ({ id, category, revision: 0 }))
  const result = validateDrafts(drafts, categories)
  assert.equal(result.invalid.length, 0)
  assert.deepEqual(
    result.updates.map((update) => update.category),
    categories
  )
  assert.equal(result.updates.length, 5)
})

test("one incomplete search identifies its row without losing the other four drafts", () => {
  const drafts = Array.from({ length: 5 }, (_, id) => ({
    id,
    category: id === 2 ? "Groc" : "Groceries",
  }))
  const before = JSON.stringify(drafts)
  const result = validateDrafts(drafts, categories)
  assert.deepEqual(
    result.invalid.map((draft) => draft.id),
    [2]
  )
  assert.equal(result.updates.length, 4)
  assert.equal(JSON.stringify(drafts), before)
  drafts[2].category = "groceries"
  assert.equal(validateDrafts(drafts, categories).invalid.length, 0)
})

test("partial, blank and ambiguous category names are not silently selected", () => {
  assert.equal(canonicalCategory("Food", categories), null)
  assert.equal(canonicalCategory("", categories), null)
  assert.equal(canonicalCategory("cafe", ["Cafe", "Café"]), null)
})
