import { expect, test, type Page } from "@playwright/test"
import { selectOption } from "./select"

const month = (
  name: string,
  expenses: string,
  partial = false,
  income = "100.00"
) => ({
  month: name,
  income,
  expenses,
  net: (Number(income) - Number(expenses)).toFixed(2),
  partial,
  has_data: true,
})

function insights(changeMonth: string) {
  return {
    currency: "EUR",
    data_from: "2026-01-01",
    data_to: "2026-03-10",
    undated_count: 1,
    months: [
      month("2026-01", "40.00"),
      month("2026-02", "60.00"),
      month("2026-03", "5.00", true),
    ],
    current: {
      months: 2,
      average_expenses: "50.00",
      net: "100.00",
      savings_rate: "50.0",
    },
    previous: null,
    categories: [
      {
        category_id: "groceries",
        category_name: "Groceries",
        total: "105.00",
        amounts: ["40.00", "60.00", "5.00"],
      },
    ],
    change: {
      month: changeMonth,
      partial: changeMonth === "2026-03",
      baseline_months: ["2026-01"],
      options: ["2026-02", "2026-03"],
      current: "60.00",
      average: "40.00",
      difference: "20.00",
      categories: [
        {
          category_id: "groceries",
          category_name: "Groceries",
          current: "60.00",
          average: "40.00",
          difference: "20.00",
        },
      ],
    },
    untagged: "0.00",
    untagged_share: "0.0",
    merchants: [
      { name: "Sample Market", amount: "105.00", count: 3, average: "35.00" },
    ],
    unattributed_amount: "0.00",
    unattributed_count: 0,
    largest: [],
  }
}

async function mockInsights(page: Page, state = { fail: false }) {
  const requests: URL[] = []
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url())
    requests.push(url)
    if (url.pathname === "/api/ledger/insights" && !state.fail)
      return route.fulfill({
        json: insights(url.searchParams.get("month") ?? "2026-02"),
      })
    return route.fulfill({
      status: 503,
      json: { detail: "Synthetic outage" },
    })
  })
  return requests
}

test("charts are labelled, filterable and open the matching transactions", async ({
  page,
}) => {
  const requests = await mockInsights(page)
  await page.goto("/?page=insights")
  await expect(
    page.getByRole("group", { name: "Average monthly spending" })
  ).toContainText("50.00 EUR")
  await expect(
    page.getByRole("button", {
      name: "Expenses in Mar 2026: 5.00 EUR (partial month)",
    })
  ).toBeVisible()
  await expect(page.getByText("1 transaction has no value date")).toBeVisible()
  await expect(
    page.getByText("20.00 EUR more than Jan 2026", { exact: false })
  ).toBeVisible()

  await page.getByRole("button", { name: "3 months", exact: true }).click()
  await selectOption(page.getByLabel("Month to compare"), "Mar 2026")
  await expect(
    page.getByText("This month is partial", { exact: false })
  ).toBeVisible()
  const last = requests
    .filter((url) => url.pathname === "/api/ledger/insights")
    .at(-1)!
  expect(last.searchParams.get("period")).toBe("3")
  expect(last.searchParams.get("month")).toBe("2026-03")

  await page
    .getByRole("button", { name: "Show payments to Sample Market" })
    .click()
  await expect(
    page.getByRole("heading", { name: "Expenses: Sample Market" })
  ).toBeVisible()
  await expect
    .poll(() =>
      requests
        .filter((url) => url.pathname === "/api/ledger/dashboard")
        .at(-1)
        ?.searchParams.get("counterparty")
    )
    .toBe("Sample Market")
  await page.getByRole("button", { name: "Back to insights" }).click()

  await page
    .getByRole("button", { name: "Groceries, Feb 2026: 60.00 EUR" })
    .click()
  await expect(
    page.getByRole("heading", { name: "Expenses: Groceries, Feb 2026" })
  ).toBeVisible()
  const opened = new URL(page.url()).searchParams
  expect(opened.get("date_from")).toBe("2026-02-01")
  expect(opened.get("date_to")).toBe("2026-02-28")
  expect(opened.get("category_id")).toBe("groceries")
})

test("a failed refresh keeps the previous insights and a mobile page does not overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const state = { fail: false }
  await mockInsights(page, state)
  await page.goto("/?page=insights")
  await expect(page.getByRole("region", { name: "Cash flow" })).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true)
  state.fail = true
  await page.getByRole("button", { name: "Refresh insights" }).click()
  await expect(page.getByRole("alert")).toContainText(
    "Synthetic outage Showing previous results."
  )
  await expect(page.getByRole("region", { name: "Cash flow" })).toBeVisible()
})
