import assert from "node:assert/strict"
import test from "node:test"
import {
  axisTicks,
  difference,
  monthRange,
  signed,
} from "../src/features/insights/values.ts"
import { parseInsights } from "../src/lib/ledger-api.ts"

const response = {
  currency: "EUR",
  data_from: "2026-03-01",
  data_to: "2026-03-31",
  undated_count: 0,
  months: [
    {
      month: "2026-03",
      income: "0.00",
      expenses: "12.00",
      net: "-12.00",
      partial: false,
      has_data: true,
    },
  ],
  current: {
    months: 1,
    average_expenses: "12.00",
    net: "-12.00",
    savings_rate: null,
  },
  previous: null,
  categories: [
    {
      category_id: null,
      category_name: "Untagged",
      total: "12.00",
      amounts: ["12.00"],
    },
  ],
  change: null,
  untagged: "12.00",
  untagged_share: "100.0",
  merchants: [],
  unattributed_amount: "12.00",
  unattributed_count: 1,
  largest: [],
}

test("insights keep exact signed amounts and reject malformed series", () => {
  const parsed = parseInsights(response)
  assert.equal(parsed.months[0].net, "-12.00")
  assert.equal(parsed.current?.savings_rate, null)
  assert.throws(() =>
    parseInsights({
      ...response,
      categories: [{ ...response.categories[0], amounts: [] }],
    })
  )
  assert.throws(() =>
    parseInsights({
      ...response,
      months: [{ ...response.months[0], expenses: 12 }],
    })
  )
})

test("insight helpers cover whole months, exact differences and round axes", () => {
  assert.deepEqual(monthRange("2028-02"), {
    date_from: "2028-02-01",
    date_to: "2028-02-29",
  })
  assert.equal(difference("9007199254740993.00", "0.01"), "9007199254740992.99")
  assert.equal(difference("1.00", "1.05"), "-0.05")
  assert.equal(signed("3.00"), "+3.00")
  assert.deepEqual(axisTicks(-800, 3200), [-1000, 0, 1000, 2000, 3000, 4000])
  assert.deepEqual(axisTicks(0, 0).slice(0, 1), [0])
})
