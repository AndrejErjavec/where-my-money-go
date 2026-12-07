import { selectOption } from "./select"
import { expect, test, type Page } from "@playwright/test"

const context = {
  default_account_id: "default",
  default_taxonomy_id: "main",
  accounts: [
    {
      id: "default",
      name: "Main account",
      currency: "EUR",
      account_number: "TEST-ACCOUNT",
    },
  ],
  taxonomies: [
    {
      id: "version1",
      taxonomy_id: "main",
      revision: 1,
      fingerprint: "synthetic",
      categories: [
        {
          id: "fees",
          definition: {
            name: "Bank fees",
            description: "Bank charges",
            examples: [],
          },
        },
      ],
    },
  ],
}
const status = {
  id: "import1",
  account_id: "default",
  status: "completed",
  row_count: 2,
  created_at: "2026-04-24T12:00:00Z",
  taxonomy_id: "main",
  taxonomy_version_id: "version1",
  taxonomy_revision: 1,
  covered_count: 0,
  pending_count: 2,
  unknown_count: 2,
  reviewed_count: 0,
  classification_status: "pending",
}
const imported = {
  status: "completed",
  import_id: "import1",
  row_count: 2,
  inserted_count: 2,
  reused_count: 0,
  already_imported: false,
  account_id: "default",
  account_created: false,
  conflicts: [],
}
const classification = {
  status: "failed",
  api_calls: 1,
  input_tokens: 0,
  output_tokens: 0,
  descriptions_sent: 2,
  estimated_cost_usd: null,
  error: "Classification failed; imported transactions remain saved.",
}
const entry = {
  id: "transaction1",
  account_id: "default",
  account_number: "TEST-ACCOUNT",
  transaction_date: "2026-04-24",
  booking_date: "2026-04-25",
  direction: "expense",
  amount: "1234567890.01",
  currency: "EUR",
  namen: "Synthetic merchant",
  counterparty: "Synthetic counterparty",
  tag: null,
  tag_stale: false,
}
const file = {
  name: "synthetic.csv",
  mimeType: "text/csv",
  buffer: Buffer.from("synthetic CSV"),
}
async function mocks(page: Page) {
  // Every API request is intercepted; these UI fixtures cannot reach a real database.
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url())
    if (url.pathname === "/api/ledger/context")
      return route.fulfill({ json: context })
    if (url.pathname === "/api/ledger/transactions")
      return route.fulfill({
        json: { entries: [], total: 0, limit: 25, offset: 0 },
      })
    if (url.pathname === "/api/review/groups")
      return route.fulfill({
        json: {
          entries: [],
          categories: ["Bank fees", "Unknown"],
          imports: [],
          needs_review_count: 0,
          inconsistent_count: 0,
          unresolved_transactions: 0,
        },
      })
    return route.fulfill({
      status: 404,
      json: { detail: "Missing synthetic route" },
    })
  })
}
test.beforeEach(async ({ page }) => {
  await mocks(page)
})

test("saves before failed tagging, retries only the saved import, and handles renamed identical uploads", async ({
  page,
}) => {
  let uploads = 0
  let retries = 0
  const digest = "a".repeat(64)
  const accepts: unknown[] = []
  let undone = 0
  await page.route("**/api/ledger/review/accept-preview*", (route) =>
    route.fulfill({
      json: {
        groups: 2,
        transactions: 5,
        left_for_review: 1,
        digest,
        taxonomy_version: "v1",
        categories: [
          { category: "Bank fees", groups: 1, transactions: 3 },
          { category: "Groceries", groups: 1, transactions: 2 },
        ],
      },
    })
  )
  await page.route("**/api/ledger/review/accept", (route) => {
    accepts.push(route.request().postDataJSON())
    return route.fulfill({ json: { batch_id: "batch1", saved: 2 } })
  })
  await page.route("**/api/ledger/review/changes/batch1/undo", (route) => {
    undone += 1
    return route.fulfill({ json: { batch_id: "batch1", saved: 2 } })
  })
  await page.route("**/api/ledger/imports", (route) => {
    uploads += 1
    expect(route.request().postData()).toContain('name="classify"\r\n\r\ntrue')
    expect(route.request().postData()).toContain(
      'name="detect_account"\r\n\r\ntrue'
    )
    expect(route.request().postData()).not.toContain('name="account_id"')
    return route.fulfill({
      status: uploads === 1 ? 201 : 200,
      json: {
        imported: {
          ...imported,
          already_imported: uploads > 1,
          account_created: uploads === 1,
        },
        status,
        classification: uploads === 1 ? classification : null,
      },
    })
  })
  await page.route("**/api/ledger/imports/import1/classify", (route) => {
    retries += 1
    expect(route.request().postDataJSON()).toEqual({
      taxonomy_id: "main",
      classify: true,
      max_batches: 4,
    })
    return route.fulfill({
      json: {
        status: {
          ...status,
          covered_count: 2,
          pending_count: 0,
          classification_status: "completed",
        },
        classification: { ...classification, status: "completed", error: null },
      },
    })
  })
  await page.goto("/")
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles(file)
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText("2 transactions saved · 0 tagged · 2 awaiting tagging")
  ).toBeVisible()
  await expect(
    page.getByText(classification.error, { exact: true })
  ).toBeVisible()
  await expect(
    page.getByText(
      "A new account was created from the file's account number.",
      {
        exact: false,
      }
    )
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Review tags", exact: true })
  ).toBeVisible()
  await page
    .getByRole("button", { name: "Accept all (2 groups)", exact: true })
    .click()
  const confirmation = page.getByRole("region", { name: "Confirm AI tags" })
  await expect(confirmation).toContainText(
    "Bank fees: 1 groups · 3 transactions"
  )
  await expect(confirmation).toContainText("1 Unknown or mixed groups stay")
  await confirmation.getByRole("button", { name: "Cancel" }).click()
  expect(accepts).toEqual([])
  await page.getByRole("button", { name: /^Accept all/ }).click()
  await confirmation
    .getByRole("button", { name: "Confirm and save", exact: true })
    .click()
  await expect(page.getByText("Accepted 2 groups.")).toBeVisible()
  expect(accepts).toEqual([
    { taxonomy_version: "v1", import_id: "import1", digest },
  ])
  await page.getByRole("button", { name: "Undo", exact: true }).click()
  await expect(page.getByText("Undone.")).toBeVisible()
  expect(undone).toBe(1)
  await page.getByRole("button", { name: "Continue AI tagging" }).click()
  await expect(
    page.getByText("2 transactions saved · 2 tagged · 0 awaiting tagging")
  ).toBeVisible()
  const reviewRequests: URL[] = []
  await page.route("**/api/ledger/review/groups*", (route) => {
    reviewRequests.push(new URL(route.request().url()))
    return route.fulfill({ status: 503, json: { detail: "Synthetic" } })
  })
  await page.getByRole("button", { name: "Review tags", exact: true }).click()
  await expect(
    page.getByText("Showing unconfirmed tags from", { exact: false })
  ).toBeVisible()
  await expect
    .poll(() => reviewRequests.at(-1)?.searchParams.get("import_id"))
    .toBe("import1")
  expect(reviewRequests.at(-1)?.searchParams.get("unreviewed")).toBe("true")
  await page
    .getByRole("button", { name: "Show all review groups", exact: true })
    .click()
  await expect
    .poll(() => reviewRequests.at(-1)?.searchParams.has("import_id"))
    .toBe(false)
  await expect(
    page.getByRole("button", { name: "Needs review", exact: true })
  ).toBeVisible()
  await page.getByRole("button", { name: "Import", exact: true }).click()
  expect(uploads).toBe(1)
  expect(retries).toBe(1)
  await page
    .getByLabel("CSV to import", { exact: true })
    .setInputFiles({ ...file, name: "renamed.csv" })
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText(
      "This CSV was already imported. No duplicate transactions were added."
    )
  ).toBeVisible()
  expect(uploads).toBe(2)
  expect(retries).toBe(1)
})

test("duplicate choices and the selected file survive history filtering and failed saves", async ({
  page,
}) => {
  let uploads = 0
  await page.route("**/api/ledger/transactions*", (route) => {
    const ids = new URL(route.request().url()).searchParams.getAll(
      "transaction_id"
    )
    return route.fulfill({
      json: {
        entries: ids.length ? [entry] : [],
        total: ids.length ? 1 : 0,
        limit: ids.length ? 100 : 25,
        offset: 0,
      },
    })
  })
  await page.route("**/api/ledger/imports", (route) => {
    uploads += 1
    if (uploads === 1)
      return route.fulfill({
        status: 409,
        json: {
          imported: {
            ...imported,
            status: "needs_review",
            import_id: null,
            inserted_count: 0,
            conflicts: [
              { row_number: 2, transaction_ids: [entry.id] },
              { row_number: 3, transaction_ids: [entry.id] },
            ],
          },
          status: null,
          classification: null,
        },
      })
    expect(route.request().postData()).toContain(
      '[{"row_number":2,"transaction_id":"transaction1"},{"row_number":3,"transaction_id":null}]'
    )
    expect(route.request().postData()).toContain('filename="synthetic.csv"')
    if (uploads === 2)
      return route.fulfill({
        status: 503,
        json: { detail: "Synthetic storage failure" },
      })
    return route.fulfill({
      status: 201,
      json: {
        imported: { ...imported, inserted_count: 1, reused_count: 1 },
        status,
        classification: null,
      },
    })
  })
  await page.goto("/")
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles(file)
  await page
    .getByRole("checkbox", {
      name: "Use AI for descriptions without a saved tag",
      exact: true,
    })
    .uncheck()
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByRole("heading", { name: "Review possible duplicates" })
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Import with these choices" })
  ).toBeDisabled()
  await expect(page.getByText("Synthetic counterparty").first()).toBeVisible()
  await page
    .getByRole("radio", {
      name: "Link CSV row 2 to existing transaction 1",
      exact: true,
    })
    .check()
  await page
    .getByRole("radio", {
      name: "Create a separate transaction for CSV row 3",
      exact: true,
    })
    .check()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByRole("button", { name: "Import with these choices" }).click()
  await expect(
    page.getByRole("alert").filter({ hasText: "Synthetic storage failure" })
  ).toBeVisible()
  await expect(
    page.getByRole("radio", {
      name: "Link CSV row 2 to existing transaction 1",
      exact: true,
    })
  ).toBeChecked()
  await expect(
    page.getByRole("radio", {
      name: "Create a separate transaction for CSV row 3",
      exact: true,
    })
  ).toBeChecked()
  await page.getByRole("button", { name: "Import with these choices" }).click()
  await expect(
    page.getByText("Saved 1 new transactions; linked 1 existing transactions.")
  ).toBeVisible()
  expect(uploads).toBe(3)
})

// The View page is removed for now; re-enable these assertions if it returns.
test("history paginates, filters, preserves decimal strings and stays usable on mobile", async ({
  page,
}) => {
  const requests: URL[] = []
  await page.route("**/api/ledger/transactions*", (route) => {
    const url = new URL(route.request().url())
    requests.push(url)
    const offset = Number(url.searchParams.get("offset") ?? 0)
    return route.fulfill({
      json: {
        entries: [
          {
            ...entry,
            id: `transaction${offset}`,
            namen: offset ? "Older purchase" : entry.namen,
            tag_stale: true,
          },
        ],
        total: 26,
        limit: 25,
        offset,
      },
    })
  })
  await page.goto("/")
  await page.getByRole("button", { name: "History", exact: true }).click()
  await expect(
    page.getByText("1234567890.01 EUR", { exact: false })
  ).toBeVisible()
  await expect(page.getByText("Needs refresh", { exact: true })).toBeVisible()
  await page
    .getByRole("button", { name: "Next transactions", exact: true })
    .click()
  await expect(page.getByText("Older purchase", { exact: true })).toBeVisible()
  await page.getByLabel("From date", { exact: true }).fill("2026-04-01")
  await expect(page.getByText(entry.namen, { exact: true })).toBeVisible()
  expect(requests.at(-1)?.searchParams.get("offset")).toBe("0")
  expect(requests.at(-1)?.searchParams.get("date_from")).toBe("2026-04-01")
  await page.screenshot({
    path: test.info().outputPath("ledger-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole("button", { name: "Toggle Sidebar" }).click()
  await expect(
    page.getByRole("button", { name: "History", exact: true })
  ).toHaveAttribute("aria-current", "page")
  await expect(page.getByLabel("CSV to import", { exact: true })).toBeHidden()
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await expect(page.getByLabel("CSV to import", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Toggle Sidebar" }).click()
  await page.getByRole("button", { name: "History", exact: true }).click()
  await expect(page.getByLabel("From date", { exact: true })).toHaveValue(
    "2026-04-01"
  )
  await page
    .getByRole("button", { name: "Previous transactions", exact: true })
    .scrollIntoViewIfNeeded()
  await page.screenshot({
    path: test.info().outputPath("ledger-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true)
})

test("history filters by one or many categories, including untagged", async ({
  page,
}) => {
  const requests: URL[] = []
  await page.route("**/api/ledger/taxonomy", (route) =>
    route.fulfill({
      json: {
        taxonomy_id: "main",
        version_id: "version1",
        revision: 1,
        categories: [
          ["fees", "Bank fees", "#22a06b"],
          ["food", "Groceries", "#ff6b4a"],
        ].map(([id, name, color]) => ({
          id,
          name,
          description: `Synthetic ${name}`,
          examples: [],
          color,
          transaction_count: 1,
        })),
      },
    })
  )
  await page.route("**/api/ledger/transactions*", (route) => {
    const url = new URL(route.request().url())
    requests.push(url)
    return route.fulfill({
      json: { entries: [entry], total: 1, limit: 25, offset: 0 },
    })
  })
  await page.goto("/")
  await page.getByRole("button", { name: "History", exact: true }).click()
  const history = page.locator("#view-history")
  const field = history.getByRole("combobox", {
    name: "Categories",
    exact: true,
  })
  const value = field.locator('[data-slot="select-value"]')
  await expect(value).toHaveText("All categories")
  await field.click()
  const popup = page.getByRole("listbox")
  await popup.getByRole("option", { name: "Groceries", exact: true }).click()
  await expect
    .poll(() => requests.at(-1)?.searchParams.getAll("category_id"))
    .toEqual(["food"])
  // The popup stays open so several categories can be toggled in a row.
  await popup.getByRole("option", { name: "Bank fees", exact: true }).click()
  await popup.getByRole("option", { name: "Untagged", exact: true }).click()
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("untagged"))
    .toBe("true")
  expect(requests.at(-1)?.searchParams.getAll("category_id")).toEqual([
    "food",
    "fees",
  ])
  expect(requests.at(-1)?.searchParams.get("offset")).toBe("0")
  await page.keyboard.press("Escape")
  await expect(value).toHaveText("3 selected")
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByRole("button", { name: "History", exact: true }).click()
  await expect(value).toHaveText("3 selected")
  await field.click()
  for (const name of ["Groceries", "Bank fees", "Untagged"])
    await popup.getByRole("option", { name, exact: true }).click()
  await expect
    .poll(() => requests.at(-1)?.searchParams.has("untagged"))
    .toBe(false)
  expect(requests.at(-1)?.searchParams.has("category_id")).toBe(false)
  await page.keyboard.press("Escape")
  await expect(value).toHaveText("All categories")
  await page.setViewportSize({ width: 390, height: 844 })
  await expect
    .poll(() =>
      page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)
    )
    .toBe(true)
})

test("history shares search, sort and type filters and retains them across navigation", async ({
  page,
}) => {
  const requests: URL[] = []
  await page.route("**/api/ledger/transactions*", (route) => {
    const url = new URL(route.request().url())
    requests.push(url)
    const filtered =
      url.searchParams.has("search") || url.searchParams.has("direction")
    const offset = Number(url.searchParams.get("offset") ?? 0)
    return route.fulfill({
      json: {
        entries: [
          {
            ...entry,
            id: `transaction${offset}`,
            namen: filtered ? "Synthetic salary" : entry.namen,
            direction: filtered ? "income" : "expense",
          },
        ],
        total: filtered ? 1 : 26,
        limit: 25,
        offset,
      },
    })
  })
  await page.goto("/")
  await page.getByRole("button", { name: "History", exact: true }).click()
  await page
    .getByRole("button", { name: "Next transactions", exact: true })
    .click()
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("offset"))
    .toBe("25")
  const history = page.locator("#view-history")
  await selectOption(
    history.getByRole("combobox", { name: "Transaction type", exact: true }),
    "income"
  )
  await selectOption(
    history.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "amount_asc"
  )
  await history
    .getByRole("searchbox", { name: "Search transactions", exact: true })
    .fill("salary")
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("search"))
    .toBe("salary")
  expect(requests.at(-1)?.searchParams.get("direction")).toBe("income")
  expect(requests.at(-1)?.searchParams.get("sort")).toBe("amount_asc")
  expect(requests.at(-1)?.searchParams.get("offset")).toBe("0")
  await expect(history.getByRole("table")).toContainText("Synthetic salary")
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByRole("button", { name: "History", exact: true }).click()
  await expect(
    history.getByRole("searchbox", { name: "Search transactions", exact: true })
  ).toHaveValue("salary")
  await expect(
    history
      .getByRole("combobox", { name: "Transaction type", exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText("Income")
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({
    path: test.info().outputPath("history-shared-filters-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
})
