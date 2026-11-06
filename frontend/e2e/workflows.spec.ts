import { selectOption, selectLabel } from "./select"
import { expect, test } from "@playwright/test"

const entries = [
  {
    id: "shop",
    namen: "SHOP",
    counterparty: "Shop Ltd",
    direction: "expense",
    count: 5,
  },
  {
    id: "salary",
    namen: "SALARY",
    counterparty: "Employer",
    direction: "income",
    count: 1,
  },
].map((entry) => ({
  ...entry,
  category: "Unknown",
  reviewed: false,
  revision: "synthetic-revision",
  needs_review: true,
  accepted_from_ai: false,
  transfer: false,
}))
const state = {
  entries,
  total: 2,
  limit: 50,
  offset: 0,
  accounts: [],
  taxonomy_version: "synthetic-version",
  categories: ["Groceries", "Cafés / bars", "Income", "Unknown"],
}

test.beforeEach(async ({ page }) => {
  await page.route("**/api/ledger/**", (route) =>
    route.fulfill({
      status: 503,
      json: {
        detail: "Other ledger panels unavailable in this review fixture.",
      },
    })
  )
  await page.route("**/api/ledger/review/groups*", (route) => {
    const q = new URL(route.request().url()).searchParams
    const rows = entries.filter(
      (entry) =>
        (!q.get("search") ||
          entry.namen.toLowerCase().includes(q.get("search")!.toLowerCase())) &&
        (!q.get("direction") || entry.direction === q.get("direction"))
    )
    return route.fulfill({
      json: { ...state, entries: rows, total: rows.length },
    })
  })
})

test("keeps dropdown selections through filters and navigation, then saves and undoes atomically", async ({
  page,
}) => {
  let saved:
    | {
        edits: {
          id: string
          category: string
          revision: string
        }[]
      }
    | undefined
  await page.route("**/api/ledger/review/changes", (route) => {
    saved = route.request().postDataJSON()
    return route.fulfill({ json: { batch_id: "batch1", saved: 2 } })
  })
  await page.route("**/api/ledger/review/changes/batch1/undo", (route) =>
    route.fulfill({ json: { batch_id: "batch1", saved: 2 } })
  )
  await page.goto("/")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await selectOption(
    page.getByRole("combobox", { name: "Tag for SHOP", exact: true }),
    "Groceries"
  )
  await selectOption(
    page.getByRole("combobox", { name: "Tag for SALARY", exact: true }),
    "Income"
  )
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await expect(page.getByLabel("CSV to import", { exact: true })).toBeVisible()
  await expect(
    page
      .getByRole("region", { name: "Review transaction tags", exact: true })
      .getByLabel("Search transactions", { exact: true })
  ).toBeHidden()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    page
      .getByRole("combobox", { name: "Tag for SHOP", exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText(selectLabel("Groceries"))
  await page
    .getByRole("region", { name: "Review transaction tags", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("salary")
  await expect(
    page
      .getByRole("region", { name: "Review transaction tags", exact: true })
      .getByLabel("Transaction type", { exact: true })
  ).toBeVisible()
  await page.getByRole("button", { name: "More filters", exact: true }).click()
  await selectOption(
    page
      .getByRole("region", { name: "Review transaction tags", exact: true })
      .getByLabel("Transaction type", { exact: true }),
    "income"
  )
  await expect(
    page
      .getByRole("combobox", { name: "Tag for SALARY", exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText(selectLabel("Income"))
  await selectOption(
    page
      .getByRole("region", { name: "Review transaction tags", exact: true })
      .getByLabel("Transaction type", { exact: true }),
    "All types"
  )
  await page
    .getByRole("region", { name: "Review transaction tags", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("")
  await expect(
    page
      .getByRole("region", { name: "Review transaction tags", exact: true })
      .getByLabel("Transaction type", { exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText("All types")
  await expect(
    page
      .getByRole("combobox", { name: "Tag for SHOP", exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText("Groceries")
  await page.getByRole("button", { name: /Save changes \(2 groups/ }).click()
  await expect(
    page.getByText("Saved 2 groups.", { exact: false })
  ).toBeVisible()
  expect(saved?.edits).toEqual([
    {
      id: "shop",
      category: "Groceries",
      revision: "synthetic-revision",
      transfers: [],
    },
    {
      id: "salary",
      category: "Income",
      revision: "synthetic-revision",
      transfers: [],
    },
  ])
  await page.getByRole("button", { name: "Undo last save" }).click()
  await expect(
    page.getByText("Restored 2 previous group decisions.")
  ).toBeVisible()
})

test("preserves drafts on conflict and supports bulk edits, skip, and explicit Unknown review", async ({
  page,
}) => {
  await page.route("**/api/ledger/review/changes", (route) =>
    route.fulfill({ status: 409, json: { detail: "Revision conflict." } })
  )
  await page.goto("/")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    page.getByRole("button", { name: "Apply to selected" })
  ).toBeHidden()
  await page
    .getByRole("checkbox", { name: "Select this page", exact: true })
    .check()
  await selectOption(
    page.getByRole("combobox", {
      name: "Tag for selected groups",
      exact: true,
    }),
    "Cafés / bars"
  )
  await page.getByRole("button", { name: "Apply to selected" }).click()
  await expect(
    page
      .getByRole("combobox", { name: "Tag for SHOP", exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText(selectLabel("Cafés / bars"))
  await page.getByRole("button", { name: /Save changes \(2 groups/ }).click()
  await expect(
    page.getByText("Revision conflict. Your unsaved edits have been kept.")
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: /Save changes \(2 groups/ })
  ).toBeEnabled()
  await page.getByRole("button", { name: "Discard changes" }).click()
  await page.getByRole("button", { name: "Skip for now" }).first().click()
  await expect(
    page.getByRole("combobox", { name: "Tag for SHOP", exact: true })
  ).toHaveCount(0)
  await page
    .getByRole("button", { name: "All transactions", exact: true })
    .click()
  await page
    .getByRole("button", { name: "Leave Unknown / reviewed" })
    .first()
    .click()
  await expect(
    page.getByRole("button", { name: /Save changes \(1 groups/ })
  ).toBeEnabled()
})

test("sidebar navigation preserves review drafts and keeps CSV confined to Import", async ({
  page,
}) => {
  await page.goto("/")
  await expect(
    page.getByRole("heading", { name: "CSV downloads" })
  ).toHaveCount(0)
  await expect(page.getByLabel("Bank CSV", { exact: true })).toHaveCount(0)
  await expect(page.getByLabel("CSV to recategorize")).toHaveCount(0)
  const sidebar = page.getByRole("navigation", { name: "Dashboard views" })
  await expect(sidebar).toBeVisible()
  const trigger = page.getByRole("button", { name: "Toggle Sidebar" })
  await trigger.click()
  await expect(sidebar).not.toBeInViewport()
  await trigger.click()
  await expect(sidebar).toBeInViewport()
  await sidebar.getByRole("button", { name: "Review", exact: true }).focus()
  await page.keyboard.press("Enter")
  await expect(
    sidebar.getByRole("button", { name: "Review", exact: true })
  ).toHaveAttribute("aria-current", "page")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(page.getByLabel("Reviewed CSV", { exact: true })).toHaveCount(0)
  await expect(page.getByLabel("File", { exact: true })).toHaveCount(0)
  await selectOption(
    page.getByRole("combobox", { name: "Tag for SHOP", exact: true }),
    "Groceries"
  )
  await page.screenshot({
    path: test.info().outputPath("desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(sidebar).toBeHidden()
  await page.getByRole("button", { name: "Toggle Sidebar" }).click()
  await sidebar.getByRole("button", { name: "Import", exact: true }).click()
  await expect(page.getByLabel("CSV to import", { exact: true })).toBeVisible()
  await expect(
    page.getByRole("dialog", { name: "Sidebar", exact: true })
  ).toBeHidden()
  await page.getByRole("button", { name: "Toggle Sidebar" }).click()
  await page.keyboard.press("Escape")
  await expect(
    page.getByRole("button", { name: "Toggle Sidebar" })
  ).toBeFocused()
  await page.getByRole("button", { name: "Toggle Sidebar" }).click()
  await sidebar.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    page
      .getByRole("combobox", { name: "Tag for SHOP", exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText(selectLabel("Groceries"))
  await expect(
    page.getByRole("heading", { name: "Review transaction tags" })
  ).toBeVisible()
  await page.screenshot({
    path: test.info().outputPath("mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true)
})

test("theme follows the system, preserves drafts, and remembers explicit choices", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "dark" })
  await page.goto("/")
  const theme = page.getByRole("combobox", { name: "Theme", exact: true })
  await expect(theme.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("system")
  )
  await expect(page.locator("html")).toHaveClass("dark")
  await page.emulateMedia({ colorScheme: "light" })
  await expect(page.locator("html")).toHaveClass("light")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  const tag = page.getByRole("combobox", { name: "Tag for SHOP", exact: true })
  await selectOption(tag, "Groceries")
  await theme.focus()
  await theme.press("Enter")
  await expect(
    page.getByRole("option", { name: "System", exact: true })
  ).toBeVisible()
  await page.screenshot({
    path: test.info().outputPath("select-menu-desktop.png"),
    fullPage: true,
  })
  await page.keyboard.press("Escape")
  await expect(theme).toBeFocused()
  await expect(theme.locator('[data-slot="select-value"]')).toHaveText("System")
  await theme.press("Enter")
  await expect(
    page.getByRole("option", { name: "System", exact: true })
  ).toBeFocused()
  await page.keyboard.press("Home")
  await expect(
    page.getByRole("option", { name: "Light", exact: true })
  ).toBeFocused()
  await page.keyboard.press("ArrowDown")
  await expect(
    page.getByRole("option", { name: "Dark", exact: true })
  ).toBeFocused()
  await page.keyboard.press("Enter")
  await expect(page.locator("html")).toHaveClass("dark")
  await expect(tag.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("Groceries")
  )
  await expect(page.locator("html")).toHaveCSS("color-scheme", "dark")
  await page.reload()
  await expect(theme.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("dark")
  )
  await expect(page.locator("html")).toHaveClass("dark")
  await page
    .getByText("Transaction Categorizer", { exact: true })
    .scrollIntoViewIfNeeded()
  await page.screenshot({
    path: test.info().outputPath("dark-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await theme.click()
  await expect(
    page.getByRole("option", { name: "Light", exact: true })
  ).toBeVisible()
  await page.screenshot({
    path: test.info().outputPath("select-menu-mobile.png"),
    fullPage: true,
  })
  await page.keyboard.press("Escape")
  await selectOption(theme, "light")
  await expect(page.locator("html")).toHaveClass("light")
  await page.emulateMedia({ colorScheme: "dark" })
  await expect(page.locator("html")).toHaveClass("light")
  await page.reload()
  await expect(theme.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("light")
  )
  await expect(page.locator("html")).toHaveClass("light")
  await selectOption(theme, "dark")
  await page.screenshot({
    path: test.info().outputPath("dark-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true)
})

test("review group sort and member search preserve category drafts and fixed type", async ({
  page,
}) => {
  const requests: URL[] = []
  page.on("request", (request) => {
    if (request.url().includes("/api/ledger/review/groups"))
      requests.push(new URL(request.url()))
  })
  await page.route("**/api/ledger/review/groups/shop/transactions*", (route) =>
    route.fulfill({
      json: {
        entries: [
          {
            id: "shop-tx",
            account_id: "default",
            account_number: null,
            transaction_date: "2026-04-22",
            booking_date: null,
            direction: "expense",
            amount: "1.00",
            currency: "EUR",
            namen: "SHOP",
            counterparty: "Shop Ltd",
            tag: null,
            tag_stale: false,
          },
        ],
        total: 1,
        limit: 25,
        offset: 0,
      },
    })
  )
  await page.goto("/")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  const review = page.getByRole("region", {
    name: "Review transaction tags",
    exact: true,
  })
  const tag = page.getByRole("combobox", { name: "Tag for SHOP", exact: true })
  await selectOption(tag, "Groceries")
  await selectOption(
    review.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "amount_desc"
  )
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("sort"))
    .toBe("amount_desc")
  await expect(tag.locator('[data-slot="select-value"]')).toHaveText(
    "Groceries"
  )
  await page
    .getByRole("row")
    .filter({ hasText: "SHOP" })
    .getByRole("button", { name: "Details and transactions", exact: true })
    .click()
  const members = page.getByRole("region", {
    name: "Transactions for SHOP",
    exact: true,
  })
  await expect(
    members.getByRole("combobox", { name: "Transaction type", exact: true })
  ).toHaveCount(0)
  await selectOption(
    members.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "amount_asc"
  )
  await members
    .getByRole("searchbox", { name: "Search transactions", exact: true })
    .fill("shop")
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("search"))
    .toBe("shop")
  expect(requests.at(-1)?.searchParams.get("sort")).toBe("amount_asc")
  expect(requests.at(-1)?.searchParams.get("offset")).toBe("0")
  expect(requests.at(-1)?.searchParams.has("direction")).toBe(false)
  await expect(tag.locator('[data-slot="select-value"]')).toHaveText(
    "Groceries"
  )
})
