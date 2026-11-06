import assert from "node:assert/strict"
import test from "node:test"
import { periodRange, trailingRange } from "../src/features/dashboard/dates.ts"
import { ledgerDashboard, parseDashboard } from "../src/lib/ledger-api.ts"

const response = {
  transactions: { entries: [], total: 0, limit: 25, offset: 0 },
  income: "184467440737095516.16",
  expenses: "0.29",
  currency: "EUR",
  categories: [
    {
      category_id: null,
      category_name: "Untagged",
      direction: "expense",
      amount: "0.29",
      count: 1,
    },
  ],
}
test("dashboard validates summaries and preserves exact large decimal strings", () => {
  assert.equal(parseDashboard(response).income, "184467440737095516.16")
  assert.equal(parseDashboard(response).categories[0].category_id, null)
  for (const change of [
    { income: 0.29 },
    { expenses: "-1.00" },
    { currency: "USD" },
    { income: "0.001" },
    { categories: [{ ...response.categories[0], count: -1 }] },
  ]) {
    assert.throws(() => parseDashboard({ ...response, ...change }))
  }
})
test("dashboard sends combined filters and pagination", async (t) => {
  t.mock.method(globalThis, "fetch", async (url: string) => {
    const query = new URL(url, "http://local.invalid").searchParams
    assert.equal(query.get("direction"), "income")
    assert.equal(query.get("search"), "Živila & cafe")
    assert.equal(query.get("date_from"), "2026-04-01")
    assert.equal(query.get("untagged"), "true")
    assert.equal(query.get("offset"), "25")
    assert.equal(query.get("sort"), "amount_desc")
    return new Response(JSON.stringify(response))
  })
  await ledgerDashboard({
    direction: "income",
    search: "Živila & cafe",
    date_from: "2026-04-01",
    untagged: true,
    offset: 25,
    sort: "amount_desc",
  })
})
test("trailing ranges include today and use local calendar days across year and leap boundaries", () => {
  assert.deepEqual(trailingRange(7, new Date(2026, 0, 3, 0, 5)), {
    date_from: "2025-12-28",
    date_to: "2026-01-03",
  })
  assert.deepEqual(trailingRange(30, new Date(2024, 2, 1)), {
    date_from: "2024-02-01",
    date_to: "2024-03-01",
  })
  assert.deepEqual(trailingRange(365, new Date(2026, 9, 25)), {
    date_from: "2025-10-26",
    date_to: "2026-10-25",
  })
})

test("period presets cover calendar months and clear the range for all time", () => {
  const today = new Date(2026, 0, 15)
  assert.deepEqual(periodRange("this_month", today), {
    date_from: "2026-01-01",
    date_to: "2026-01-31",
  })
  assert.deepEqual(periodRange("last_month", today), {
    date_from: "2025-12-01",
    date_to: "2025-12-31",
  })
  assert.deepEqual(periodRange("last_month", new Date(2024, 2, 31)), {
    date_from: "2024-02-01",
    date_to: "2024-02-29",
  })
  assert.deepEqual(periodRange("all", today), {
    date_from: undefined,
    date_to: undefined,
  })
  assert.deepEqual(periodRange("7d", today), trailingRange(7, today))
})
