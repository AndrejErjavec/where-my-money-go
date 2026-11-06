import { selectOption, selectLabel } from "./select"
import { expect, test, type Page } from "@playwright/test"

const entries = Array.from({ length: 28 }, (_, index) => ({
  id: `tx-${index}`,
  account_id: "default",
  account_number: "TEST-ACCOUNT",
  booking_date: null,
  transaction_date: index === 27 ? "2026-04-25" : "2026-04-24",
  direction: index === 27 ? "income" : "expense",
  amount: index === 27 ? "1000.00" : index === 26 ? "2.50" : "10.00",
  currency: "EUR",
  namen:
    index === 27
      ? "Synthetic salary"
      : index === 26
        ? "Synthetic cafe"
        : `Synthetic groceries ${index}`,
  counterparty: "Synthetic merchant",
  tag_stale: false,
  tag: {
    category_id: index === 26 ? "cafe" : "groceries",
    category_name: index === 26 ? "Cafés / bars" : "Groceries",
    source: "ai",
    reviewed: false,
    revision: 1,
  },
}))
async function mockDashboard(page: Page) {
  const requests: URL[] = []
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url())
    if (url.pathname !== "/api/ledger/dashboard")
      return route.fulfill({
        status: 503,
        json: { detail: "Other synthetic panels unavailable" },
      })
    requests.push(url)
    const query = url.searchParams
    const matching = entries.filter(
      (entry) =>
        (!query.get("direction") ||
          entry.direction === query.get("direction")) &&
        (!query.get("search") ||
          entry.namen
            .toLowerCase()
            .includes(query.get("search")!.toLowerCase())) &&
        (!query.get("category_id") ||
          entry.tag.category_id === query.get("category_id")) &&
        (!query.get("date_from") ||
          entry.transaction_date >= query.get("date_from")!) &&
        (!query.get("date_to") ||
          entry.transaction_date <= query.get("date_to")!)
    )
    const totalFor = (rows: typeof entries) =>
      (
        rows.reduce(
          (sum, entry) => sum + Math.round(Number(entry.amount) * 100),
          0
        ) / 100
      ).toFixed(2)
    const offset = Number(query.get("offset") ?? 0)
    const categories = ["groceries", "cafe"].flatMap((id) =>
      ["income", "expense"].flatMap((direction) => {
        const rows = matching.filter(
          (entry) =>
            entry.tag.category_id === id && entry.direction === direction
        )
        return rows.length
          ? [
              {
                category_id: id,
                category_name: rows[0].tag.category_name,
                direction,
                amount: totalFor(rows),
                count: rows.length,
              },
            ]
          : []
      })
    )
    const sort = query.get("sort") ?? "date_desc"
    const sorted = [...matching].sort((left, right) => {
      const byDate = right.transaction_date.localeCompare(left.transaction_date)
      const tie = byDate || right.id.localeCompare(left.id)
      if (sort === "date_asc") return -byDate || right.id.localeCompare(left.id)
      if (sort.startsWith("amount")) {
        const a = BigInt(left.amount.replace(".", ""))
        const b = BigInt(right.amount.replace(".", ""))
        const byAmount = a < b ? -1 : a > b ? 1 : 0
        return (sort === "amount_asc" ? byAmount : -byAmount) || tie
      }
      return tie
    })
    return route.fulfill({
      json: {
        transactions: {
          entries: sorted.slice(offset, offset + 25),
          total: matching.length,
          limit: 25,
          offset,
        },
        income: totalFor(
          matching.filter((entry) => entry.direction === "income")
        ),
        expenses: totalFor(
          matching.filter((entry) => entry.direction === "expense")
        ),
        currency: "EUR",
        categories,
      },
    })
  })
  return requests
}

test("dashboard scopes totals and pies by date/category while list search remains local on desktop and mobile", async ({
  page,
}) => {
  await mockDashboard(page)
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "1000.00 EUR"
  )
  await expect(page.getByText("1–25 of 28 matching transactions")).toBeVisible()
  await expect(
    page
      .getByRole("list", { name: "Expenses category amounts", exact: true })
      .getByRole("button")
  ).toHaveText([
    "Groceries260.00 EUR 26 transactions",
    "Cafés / bars2.50 EUR 1 transactions",
  ])
  await page.screenshot({
    path: test.info().outputPath("dashboard-desktop.png"),
    fullPage: true,
  })
  await page.getByRole("button", { name: "Next results", exact: true }).click()
  await expect(
    page.getByText("26–28 of 28 matching transactions")
  ).toBeVisible()
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  await page
    .getByRole("button", {
      name: "Expenses: Cafés / bars, 2.50 EUR",
      exact: true,
    })
    .focus()
  await page.keyboard.press("Enter")
  await expect(page.getByText("1–1 of 1 matching transactions")).toBeVisible()
  await expect(page).toHaveURL(/page=transactions/)
  expect(new URL(page.url()).searchParams.get("direction")).toBe("expense")
  await expect(page.getByLabel("Total expenses", { exact: true })).toBeHidden()
  await page
    .getByRole("button", { name: "Back to dashboard", exact: true })
    .click()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("salary")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "1000.00 EUR"
  )
  await expect(page.getByText("1–1 of 1 matching transactions")).toBeVisible()
  await selectOption(page.getByLabel("Period", { exact: true }), "custom")
  await page.getByLabel("Dashboard to date", { exact: true }).fill("2026-04-24")
  await expect(
    page.getByText("No transactions match these filters.")
  ).toBeVisible()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(
    page.getByLabel("Dashboard to date", { exact: true })
  ).toHaveValue("2026-04-24")
  await page.setViewportSize({ width: 390, height: 844 })
  await page
    .getByRole("button", {
      name: "Filter by Groceries from expenses",
      exact: true,
    })
    .click()
  await expect(
    page.getByRole("heading", { name: "Expenses: Groceries", exact: true })
  ).toBeVisible()
  await page
    .getByRole("button", { name: "Back to dashboard", exact: true })
    .click()
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  await page.screenshot({
    path: test.info().outputPath("dashboard-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
})

test("date shortcuts, invalid dates, failed requests and retries preserve filters", async ({
  page,
}) => {
  const requests = await mockDashboard(page)
  await page.clock.install({ time: new Date(2026, 9, 25, 12) })
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(
    page.getByRole("region", { name: "Dashboard overview", exact: true })
  ).toHaveAttribute("aria-busy", "false")
  await expect(
    page.getByRole("region", { name: "Matching transactions", exact: true })
  ).toHaveAttribute("aria-busy", "false")
  const period = page.getByLabel("Period", { exact: true })
  await expect(
    page.getByLabel("Dashboard from date", { exact: true })
  ).toBeHidden()
  for (const [value, from, to] of [
    ["this_month", "2026-10-01", "2026-10-31"],
    ["last_month", "2026-09-01", "2026-09-30"],
    ["7d", "2026-10-19", "2026-10-25"],
    ["30d", "2026-09-26", "2026-10-25"],
    ["365d", "2025-10-26", "2026-10-25"],
  ]) {
    await selectOption(period, value)
    await expect
      .poll(() => {
        const last = requests.findLast((url) => url.searchParams.has("sort"))
        return [
          last?.searchParams.get("date_from"),
          last?.searchParams.get("date_to"),
        ]
      })
      .toEqual([from, to])
  }
  await selectOption(period, "custom")
  await expect(
    page.getByLabel("Dashboard from date", { exact: true })
  ).toHaveValue("2025-10-26")
  await expect(
    page.getByLabel("Dashboard to date", { exact: true })
  ).toHaveValue("2026-10-25")
  await page
    .getByLabel("Dashboard from date", { exact: true })
    .fill("2026-11-01")
  await expect(
    page.getByRole("alert").filter({ hasText: "From date must be" })
  ).toBeVisible()
  await expect(page.getByLabel("Total expenses", { exact: true })).toBeVisible()
  await expect(
    page.getByText("Showing previous overview until the dates are valid.")
  ).toBeVisible()
  await selectOption(page.getByLabel("Period", { exact: true }), "all")
  await expect(page.getByLabel("Total expenses", { exact: true })).toBeVisible()
  await expect(
    page.getByRole("region", { name: "Dashboard overview", exact: true })
  ).toHaveAttribute("aria-busy", "false")
  await expect(
    page.getByRole("region", { name: "Matching transactions", exact: true })
  ).toHaveAttribute("aria-busy", "false")
  await page.route(
    "**/api/ledger/dashboard*",
    (route) =>
      route.fulfill({
        status: 503,
        json: { detail: "Synthetic dashboard failure" },
      }),
    { times: 1 }
  )
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("cafe")
  await expect(
    page.getByRole("alert").filter({ hasText: "Synthetic dashboard failure" })
  ).toBeVisible()
  await expect(
    page
      .getByRole("region", { name: "Matching transactions", exact: true })
      .getByLabel("Search transactions", { exact: true })
  ).toHaveValue("cafe")
  await page
    .getByRole("button", { name: "Refresh transactions", exact: true })
    .click()
  await expect(
    page
      .getByRole("table", { name: "Dashboard transactions", exact: true })
      .getByRole("row")
      .nth(1)
  ).toContainText("Synthetic cafe")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  expect(
    requests
      .findLast((url) => url.searchParams.has("sort"))
      ?.searchParams.get("search")
  ).toBe("cafe")
})

test("a late response cannot replace a newer search result", async ({
  page,
}) => {
  await mockDashboard(page)
  const delayed = Promise.withResolvers<void>()
  await page.route("**/api/ledger/dashboard*", async (route) => {
    const query = new URL(route.request().url()).searchParams
    if (query.get("search") !== "slow") return route.fallback()
    await delayed.promise
    return route.fulfill({
      json: {
        transactions: { entries: [], total: 0, limit: 25, offset: 0 },
        income: "0.00",
        expenses: "0.00",
        currency: "EUR",
        categories: [],
      },
    })
  })
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total expenses", { exact: true })).toBeVisible()
  const started = page.waitForRequest(
    (request) => new URL(request.url()).searchParams.get("search") === "slow"
  )
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("slow")
  await started
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("salary")
  await expect(page.getByText("1–1 of 1 matching transactions")).toBeVisible()
  const finished = page.waitForResponse(
    (response) => new URL(response.url()).searchParams.get("search") === "slow"
  )
  delayed.resolve()
  await finished
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "1000.00 EUR"
  )
  await expect(
    page
      .getByRole("table", { name: "Dashboard transactions", exact: true })
      .getByText("Synthetic salary", { exact: true })
  ).toBeVisible()
  await expect(
    page.getByText("No transactions match these filters.")
  ).toHaveCount(0)
})

test("list sorting resets pagination and persists with search filters", async ({
  page,
}) => {
  const requests = await mockDashboard(page)
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  const list = page.getByRole("table", {
    name: "Dashboard transactions",
    exact: true,
  })
  const sort = page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Sort transactions", { exact: true })
  await expect(sort.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("date_desc")
  )
  await expect(list.getByRole("row").nth(1)).toContainText("Synthetic salary")
  await page.getByRole("button", { name: "Next results", exact: true }).click()
  await expect(
    page.getByText("26–28 of 28 matching transactions")
  ).toBeVisible()
  for (const [value, first] of [
    ["amount_asc", "Synthetic cafe"],
    ["amount_desc", "Synthetic salary"],
    ["date_asc", "24. 04. 2026"],
    ["date_desc", "Synthetic salary"],
  ]) {
    await selectOption(sort, value)
    await expect(
      page.getByRole("region", { name: "Matching transactions", exact: true })
    ).toHaveAttribute("aria-busy", "false")
    await expect(list.getByRole("row").nth(1)).toContainText(first)
    expect(
      requests
        .findLast((url) => url.searchParams.has("sort"))
        ?.searchParams.get("sort")
    ).toBe(value)
    expect(
      requests
        .findLast((url) => url.searchParams.has("sort"))
        ?.searchParams.get("offset")
    ).toBe("0")
  }
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("groceries")
  await expect(page.getByText("1–25 of 26 matching transactions")).toBeVisible()
  await selectOption(sort, "amount_asc")
  await expect(
    page.getByRole("region", { name: "Matching transactions", exact: true })
  ).toHaveAttribute("aria-busy", "false")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  expect(
    requests
      .findLast((url) => url.searchParams.has("sort"))
      ?.searchParams.get("search")
  ).toBe("groceries")
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(sort.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("amount_asc")
  )
  await expect(
    page
      .getByRole("region", { name: "Matching transactions", exact: true })
      .getByLabel("Search transactions", { exact: true })
  ).toHaveValue("groceries")
  const search = page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
  await search.fill("Synthetic c")
  await expect(page.getByText("1–1 of 1 matching transactions")).toBeVisible()
  await search.pressSequentially("afe")
  await expect(search).toHaveValue("Synthetic cafe")
  await expect(list.getByRole("row").nth(1)).toContainText("Synthetic cafe")
  await page.setViewportSize({ width: 390, height: 844 })
  await selectOption(sort, "date_asc")
  await expect(list.getByRole("row").nth(1)).toContainText("Synthetic cafe")
  await search.fill("no matching transaction")
  await expect(
    page.getByText("No transactions match these filters.")
  ).toBeVisible()
  await expect(sort).toBeVisible()
  await expect(search).toBeVisible()
  await search.fill("salary")
  await expect(list.getByRole("row").nth(1)).toContainText("Synthetic salary")
  await page.screenshot({
    path: test.info().outputPath("list-sort-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
})

test("list updates preserve overview nodes, focus and scroll during slow requests and errors", async ({
  page,
}) => {
  const requests = await mockDashboard(page)
  let documentRequests = 0
  page.on("request", (request) => {
    if (request.resourceType() === "document") documentRequests += 1
  })
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  const overview = page.getByRole("region", {
    name: "Dashboard overview",
    exact: true,
  })
  const list = page.getByRole("region", {
    name: "Matching transactions",
    exact: true,
  })
  const table = list.getByRole("table", {
    name: "Dashboard transactions",
    exact: true,
  })
  const search = list.getByLabel("Search transactions", { exact: true })
  await expect(overview).toHaveAttribute("aria-busy", "false")
  await expect(list).toHaveAttribute("aria-busy", "false")
  const overviewNode = await overview.elementHandle()
  const previousRow = await table.getByRole("row").nth(1).elementHandle()
  const originalOverview = await overview.innerHTML()
  const overviewRequests = requests.filter(
    (url) => !url.searchParams.has("sort")
  ).length
  const delayed = Promise.withResolvers<void>()
  await page.route("**/api/ledger/dashboard*", async (route) => {
    if (new URL(route.request().url()).searchParams.get("search") !== "cafe")
      return route.fallback()
    await delayed.promise
    return route.fallback()
  })
  await search.scrollIntoViewIfNeeded()
  const scrollBefore = await page.evaluate(() => scrollY)
  const started = page.waitForRequest(
    (request) => new URL(request.url()).searchParams.get("search") === "cafe"
  )
  await search.fill("cafe")
  await started
  await expect(list).toHaveAttribute("aria-busy", "true")
  await expect(overview).toHaveAttribute("aria-busy", "false")
  await expect(search).toBeFocused()
  expect(await overviewNode?.evaluate((node) => node.isConnected)).toBe(true)
  expect(await previousRow?.evaluate((node) => node.isConnected)).toBe(true)
  expect(await overview.innerHTML()).toBe(originalOverview)
  expect(
    Math.abs((await page.evaluate(() => scrollY)) - scrollBefore)
  ).toBeLessThan(2)
  delayed.resolve()
  await expect(list).toHaveAttribute("aria-busy", "false")
  await expect(table.getByRole("row").nth(1)).toContainText("Synthetic cafe")
  await expect(search).toBeFocused()
  expect(await overview.innerHTML()).toBe(originalOverview)
  await selectOption(
    list.getByLabel("Sort transactions", { exact: true }),
    "amount_asc"
  )
  await expect(list).toHaveAttribute("aria-busy", "false")
  await page.route(
    "**/api/ledger/dashboard*",
    (route) =>
      route.fulfill({
        status: 503,
        json: { detail: "Synthetic list-only failure" },
      }),
    { times: 1 }
  )
  await list
    .getByRole("button", { name: "Refresh transactions", exact: true })
    .click()
  await expect(list.getByRole("alert")).toHaveText(
    "Synthetic list-only failure Showing previous results."
  )
  await expect(table.getByRole("row").nth(1)).toContainText("Synthetic cafe")
  expect(await overview.innerHTML()).toBe(originalOverview)
  await list
    .getByRole("button", { name: "Refresh transactions", exact: true })
    .click()
  await expect(list).toHaveAttribute("aria-busy", "false")
  await expect(list.getByRole("alert")).toHaveCount(0)
  await list.screenshot({
    path: test.info().outputPath("list-local-desktop.png"),
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await search.fill("salary")
  await expect(list).toHaveAttribute("aria-busy", "false")
  await expect(table.getByRole("row").nth(1)).toContainText("Synthetic salary")
  expect(await overview.innerHTML()).toBe(originalOverview)
  expect(requests.filter((url) => !url.searchParams.has("sort")).length).toBe(
    overviewRequests
  )
  expect(documentRequests).toBe(1)
  await list.screenshot({
    path: test.info().outputPath("list-local-mobile.png"),
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
})

test("date filters retain the loaded overview and rows while refreshing and reset list pagination", async ({
  page,
}) => {
  const requests = await mockDashboard(page)
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  const overview = page.getByRole("region", {
    name: "Dashboard overview",
    exact: true,
  })
  const list = page.getByRole("region", {
    name: "Matching transactions",
    exact: true,
  })
  await expect(overview).toHaveAttribute("aria-busy", "false")
  await expect(list).toHaveAttribute("aria-busy", "false")
  await list.getByRole("button", { name: "Next results", exact: true }).click()
  await expect(
    page.getByText("26–28 of 28 matching transactions")
  ).toBeVisible()
  const overviewNode = await overview.elementHandle()
  const row = await list.getByRole("row").nth(1).elementHandle()
  const delayed = Promise.withResolvers<void>()
  await page.route("**/api/ledger/dashboard*", async (route) => {
    if (
      new URL(route.request().url()).searchParams.get("date_to") !==
      "2026-04-24"
    )
      return route.fallback()
    await delayed.promise
    return route.fallback()
  })
  const started = page.waitForRequest(
    (request) =>
      new URL(request.url()).searchParams.get("date_to") === "2026-04-24"
  )
  await selectOption(page.getByLabel("Period", { exact: true }), "custom")
  await page.getByLabel("Dashboard to date", { exact: true }).fill("2026-04-24")
  await started
  await expect(overview).toHaveAttribute("aria-busy", "true")
  await expect(list).toHaveAttribute("aria-busy", "true")
  expect(await overviewNode?.evaluate((node) => node.isConnected)).toBe(true)
  expect(await row?.evaluate((node) => node.isConnected)).toBe(true)
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "1000.00 EUR"
  )
  delayed.resolve()
  await expect(overview).toHaveAttribute("aria-busy", "false")
  await expect(list).toHaveAttribute("aria-busy", "false")
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "0.00 EUR"
  )
  await expect(page.getByText("1–25 of 27 matching transactions")).toBeVisible()
  await selectOption(page.getByLabel("Period", { exact: true }), "all")
  await expect(list).toHaveAttribute("aria-busy", "false")
  await expect(page.getByText("1–25 of 28 matching transactions")).toBeVisible()
  expect(
    requests
      .findLast((url) => url.searchParams.has("sort"))
      ?.searchParams.get("offset")
  ).toBe("0")
})

for (const direction of ["income", "expense"] as const) {
  test(`category drilldown keeps ${direction} only across reload and Back`, async ({
    page,
  }) => {
    await mockDashboard(page)
    await page.goto("/?page=dashboard")
    const section = direction === "income" ? "income" : "expenses"
    await page
      .getByRole("button", {
        name: `Filter by Groceries from ${section}`,
        exact: true,
      })
      .click()
    const detail = page.getByRole("region", {
      name: "Category transactions",
      exact: true,
    })
    await expect(
      detail.getByText(
        direction === "income"
          ? "1–1 of 1 matching transactions"
          : "1–25 of 26 matching transactions"
      )
    ).toBeVisible()
    await expect(
      detail.getByRole("combobox", { name: "Transaction type", exact: true })
    ).toHaveCount(0)
    await expect(
      detail.getByRole("combobox", { name: "Sort transactions", exact: true })
    ).toBeVisible()
    await expect(
      detail.getByRole("searchbox", {
        name: "Search transactions",
        exact: true,
      })
    ).toBeVisible()
    expect(new URL(page.url()).searchParams.get("direction")).toBe(direction)
    expect(new URL(page.url()).searchParams.get("category_id")).toBe(
      "groceries"
    )
    await expect(detail.getByRole("table")).not.toContainText("Synthetic cafe")
    if (direction === "expense")
      await expect(detail.getByRole("table")).not.toContainText(
        "Synthetic salary"
      )
    await page.reload()
    await expect(detail.getByRole("table")).toBeVisible()
    await page.goBack()
    await expect(page.getByLabel("Total income", { exact: true })).toBeVisible()
    await page.goForward()
    await expect(detail.getByRole("table")).toBeVisible()
    await detail.screenshot({
      path: test.info().outputPath(`category-${direction}-desktop.png`),
    })
    await page.setViewportSize({ width: 390, height: 844 })
    await detail.screenshot({
      path: test.info().outputPath(`category-${direction}-mobile.png`),
    })
  })
}

test("untagged transactions in the period link straight to Review", async ({
  page,
}) => {
  await page.route("**/api/ledger/dashboard*", (route) =>
    route.fulfill({
      json: {
        transactions: { entries: [], total: 0, limit: 25, offset: 0 },
        income: "0.00",
        expenses: "5.00",
        currency: "EUR",
        categories: [
          {
            category_id: null,
            category_name: "Untagged",
            direction: "expense",
            amount: "5.00",
            count: 3,
          },
        ],
      },
    })
  )
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(
    page.getByText("3 untagged transactions in this period.")
  ).toBeVisible()
  await page.getByRole("button", { name: "Review them", exact: true }).click()
  await expect(
    page.getByRole("button", { name: "Review", exact: true })
  ).toHaveAttribute("aria-current", "page")
})

test("type filtering is local to the dashboard list and works with search and sort", async ({
  page,
}) => {
  const requests = await mockDashboard(page)
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  const list = page.getByRole("region", {
    name: "Matching transactions",
    exact: true,
  })
  await selectOption(
    list.getByRole("combobox", { name: "Transaction type", exact: true }),
    "income"
  )
  await expect(list.getByText("1–1 of 1 matching transactions")).toBeVisible()
  await expect(list.getByRole("table")).toContainText("Synthetic salary")
  await expect(list.getByRole("table")).not.toContainText("Synthetic cafe")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "262.50 EUR"
  )
  await selectOption(
    list.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "amount_asc"
  )
  await list
    .getByRole("searchbox", { name: "Search transactions", exact: true })
    .fill("salary")
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("search"))
    .toBe("salary")
  expect(requests.at(-1)?.searchParams.get("direction")).toBe("income")
  expect(requests.at(-1)?.searchParams.get("sort")).toBe("amount_asc")
  expect(requests.at(-1)?.searchParams.get("offset")).toBe("0")
})

for (const width of [1280, 390]) {
  test(`category summaries show six rows and an inline collapsible list at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 })
    const categories = [
      { category_id: "theta", category_name: "Theta", amount: "1.00" },
      {
        category_id: "beta",
        category_name: "Beta",
        amount: "90071992547409.92",
      },
      { category_id: "eta", category_name: "Eta", amount: "1.00" },
      { category_id: "zeta", category_name: "Zeta", amount: "2.00" },
      { category_id: "epsilon", category_name: "Epsilon", amount: "3.00" },
      { category_id: "delta", category_name: "Delta", amount: "4.00" },
      { category_id: "gamma", category_name: "Gamma", amount: "5.00" },
      {
        category_id: "alpha",
        category_name: "Alpha",
        amount: "90071992547409.93",
      },
    ].map((category) => ({ ...category, count: 1, direction: "expense" }))
    await page.route("**/api/**", (route) => {
      if (new URL(route.request().url()).pathname !== "/api/ledger/dashboard")
        return route.fulfill({
          status: 503,
          json: { detail: "Unavailable in synthetic fixture" },
        })
      return route.fulfill({
        json: {
          income: "100.00",
          expenses: "180143985094836.85",
          currency: "EUR",
          categories: [
            ...categories,
            {
              category_id: "salary",
              category_name: "Income",
              amount: "100.00",
              count: 1,
              direction: "income",
            },
          ],
          transactions: { entries: [], total: 0, limit: 25, offset: 0 },
        },
      })
    })
    await page.goto("/")
    if (width === 390)
      await page.getByRole("button", { name: "Toggle Sidebar" }).click()
    await page.getByRole("button", { name: "Dashboard", exact: true }).click()
    const list = page.getByRole("list", {
      name: "Expenses category amounts",
      exact: true,
    })
    await expect(list.getByRole("button")).toHaveCount(6)
    for (const [index, name] of [
      "Alpha",
      "Beta",
      "Gamma",
      "Delta",
      "Epsilon",
      "Zeta",
    ].entries())
      await expect(list.getByRole("button").nth(index)).toHaveAttribute(
        "aria-label",
        `Filter by ${name} from expenses`
      )
    await expect(list).not.toContainText("Theta")
    await expect(
      page
        .getByRole("group", { name: "Expenses category band", exact: true })
        .getByRole("button")
    ).toHaveCount(8)
    await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
      "180143985094836.85 EUR"
    )
    await expect(
      page.getByRole("button", { name: /Other income categories/ })
    ).toHaveCount(0)
    const trigger = page.locator(
      'summary[aria-label="Other expenses categories (2)"]'
    )
    const remaining = page.getByRole("list", {
      name: "Other expenses categories",
      exact: true,
      includeHidden: true,
    })
    await expect(remaining).toBeHidden()
    await trigger.focus()
    await page.keyboard.press("Enter")
    await expect(remaining).toBeVisible()
    await expect(remaining.getByRole("button")).toHaveCount(2)
    await expect(remaining.getByRole("button").nth(0)).toHaveAttribute(
      "aria-label",
      "Filter by Eta from expenses"
    )
    await expect(remaining).toContainText("1.00 EUR")
    await page.screenshot({
      path: test.info().outputPath(`category-overflow-${width}.png`),
      fullPage: true,
    })
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth
      )
    ).toBe(true)
    await trigger.focus()
    await page.keyboard.press("Space")
    await expect(remaining).toBeHidden()
    await expect(trigger).toBeFocused()
    await trigger.click()
    await remaining
      .getByRole("button", {
        name: "Filter by Theta from expenses",
        exact: true,
      })
      .focus()
    await page.keyboard.press("Enter")
    await expect(page).toHaveURL(/page=transactions/)
    expect(new URL(page.url()).searchParams.get("category_id")).toBe("theta")
    expect(new URL(page.url()).searchParams.get("direction")).toBe("expense")
  })
}
