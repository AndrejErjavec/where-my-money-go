import { expect, test } from "@playwright/test"

const entries = [
  {
    id: "shop",
    namen: "SHOP",
    recipient: "Shop Ltd",
    type: "expense",
    count: 5,
  },
  {
    id: "salary",
    namen: "SALARY",
    recipient: "Employer",
    type: "income",
    count: 1,
  },
].map((entry) => ({
  ...entry,
  category: "Unknown",
  reviewed: false,
  revision: 0,
  needs_review: true,
  inconsistent: false,
  source: "description cache",
  examples: [
    {
      filename: "bank.csv",
      row_index: 2,
      namen: entry.namen,
      imported_tag: "Unknown",
    },
  ],
}))

const state = {
  entries,
  categories: ["Groceries", "Cafés / bars", "Income", "Unknown"],
  imports: [
    { id: "file1", filename: "bank.csv", row_count: 6 },
    { id: "file2", filename: "other.csv", row_count: 6 },
  ],
  needs_review_count: 2,
  inconsistent_count: 0,
  unresolved_transactions: 6,
}

test.beforeEach(async ({ page }) => {
  // Keep new ledger reads isolated from any developer backend running on port 8000.
  await page.route("**/api/ledger/**", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Ledger unavailable in this legacy workflow fixture." },
    })
  )
  await page.route("**/api/review/groups*", (route) =>
    route.fulfill({ json: state })
  )
})

test("keeps dropdown selections through filters and file changes, then saves and undoes atomically", async ({
  page,
}) => {
  let saved:
    | {
        updates: {
          id: string
          category: string
          revision: number
          reviewed: boolean
        }[]
      }
    | undefined
  await page.route("**/api/review/changes", (route) => {
    saved = route.request().postDataJSON()
    return route.fulfill({ json: { batch_id: "batch1", saved: 2 } })
  })
  await page.route("**/api/review/changes/batch1/undo", (route) =>
    route.fulfill({ json: { undone: 2 } })
  )
  await page.goto("/")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await page
    .getByRole("combobox", { name: "Tag for SHOP", exact: true })
    .selectOption("Groceries")
  await page
    .getByRole("combobox", { name: "Tag for SALARY", exact: true })
    .selectOption("Income")
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await expect(page.getByLabel("CSV to import", { exact: true })).toBeVisible()
  await expect(page.getByLabel("Search", { exact: true })).toBeHidden()
  await page.getByRole("button", { name: "View", exact: true }).click()
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    page.getByRole("combobox", { name: "Tag for SHOP", exact: true })
  ).toHaveValue("Groceries")
  await page.getByLabel("Search", { exact: true }).fill("salary")
  await page.getByLabel("File", { exact: true }).selectOption("file2")
  await expect(
    page.getByRole("combobox", { name: "Tag for SALARY", exact: true })
  ).toHaveValue("Income")
  await page.getByRole("button", { name: /Save changes \(2 groups/ }).click()
  await expect(
    page.getByText("Saved 2 groups.", { exact: false })
  ).toBeVisible()
  expect(saved?.updates).toEqual([
    { id: "shop", category: "Groceries", reviewed: true, revision: 0 },
    { id: "salary", category: "Income", reviewed: true, revision: 0 },
  ])
  await page.getByRole("button", { name: "Undo last save" }).click()
  await expect(
    page.getByText("Restored 2 previous group decisions.")
  ).toBeVisible()
})

test("preserves drafts on conflict and supports bulk edits, skip, and explicit Unknown review", async ({
  page,
}) => {
  await page.route("**/api/review/changes", (route) =>
    route.fulfill({ status: 409, json: { detail: "Revision conflict." } })
  )
  await page.goto("/")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await page
    .getByRole("checkbox", { name: "Select this page", exact: true })
    .check()
  await page
    .getByRole("combobox", { name: "Tag for selected groups", exact: true })
    .fill("cafes/bars")
  await page.getByRole("button", { name: "Apply to selected" }).click()
  await expect(
    page.getByRole("combobox", { name: "Tag for SHOP", exact: true })
  ).toHaveValue("Cafés / bars")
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
  await page.getByRole("button", { name: "All tagged", exact: true }).click()
  await page
    .getByRole("button", { name: "Leave Unknown / reviewed" })
    .first()
    .click()
  await expect(
    page.getByRole("button", { name: /Save changes \(1 groups/ })
  ).toBeEnabled()
})

test("sidebar navigation keeps reviewed uploads available without CSV download tools", async ({
  page,
}) => {
  await page.route("**/api/cache/confirm", (route) =>
    route.fulfill({ json: { confirmed: 2 } })
  )
  await page.goto("/")
  const file = {
    name: "bank.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("NAMEN;DOBRO;BREME\nSHOP;;10\n"),
  }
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
  await page.getByLabel("Reviewed CSV", { exact: true }).setInputFiles(file)
  await page.getByRole("button", { name: "Save confirmed mappings" }).click()
  await expect(page.getByText("Saved 2 confirmed mappings.")).toBeVisible()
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
  await expect(page.getByText("Saved 2 confirmed mappings.")).toBeVisible()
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
  await expect(theme).toHaveValue("system")
  await expect(page.locator("html")).toHaveClass("dark")
  await page.emulateMedia({ colorScheme: "light" })
  await expect(page.locator("html")).toHaveClass("light")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  const tag = page.getByRole("combobox", { name: "Tag for SHOP", exact: true })
  await tag.selectOption("Groceries")
  await theme.selectOption("dark")
  await expect(page.locator("html")).toHaveClass("dark")
  await expect(tag).toHaveValue("Groceries")
  await expect(page.locator("html")).toHaveCSS("color-scheme", "dark")
  await page.reload()
  await expect(theme).toHaveValue("dark")
  await expect(page.locator("html")).toHaveClass("dark")
  await page
    .getByText("Transaction Categorizer", { exact: true })
    .scrollIntoViewIfNeeded()
  await page.screenshot({
    path: test.info().outputPath("dark-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await theme.selectOption("light")
  await expect(page.locator("html")).toHaveClass("light")
  await page.emulateMedia({ colorScheme: "dark" })
  await expect(page.locator("html")).toHaveClass("light")
  await page.reload()
  await expect(theme).toHaveValue("light")
  await expect(page.locator("html")).toHaveClass("light")
  await theme.selectOption("dark")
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
