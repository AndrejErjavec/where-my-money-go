import { expect, test, type Page } from "@playwright/test"
import { selectOption } from "./select"

const entry = {
  id: "manual-1",
  account_id: "default",
  account_number: "TEST-ACCOUNT",
  booking_date: null,
  transaction_date: "2026-04-24",
  direction: "expense",
  amount: "4.50",
  currency: "EUR",
  namen: "Synthetic cash coffee",
  counterparty: null,
  tag_stale: false,
  tag: null,
  source: "manual",
}

async function mockLedger(page: Page) {
  const state = {
    saved: [] as Record<string, unknown>[],
    failures: 1,
    entries: [entry],
    sources: [] as (string | null)[],
    deleted: [] as string[],
  }
  await page.route("**/api/**", (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.pathname === "/api/ledger/context")
      return route.fulfill({
        json: {
          default_account_id: "default",
          default_taxonomy_id: "local-default",
          accounts: [
            {
              id: "default",
              name: "Main account",
              currency: "EUR",
              account_number: "TEST-ACCOUNT",
            },
          ],
          taxonomies: [],
        },
      })
    if (url.pathname === "/api/ledger/transactions") {
      if (request.method() === "POST") {
        state.saved.push(request.postDataJSON())
        return state.failures-- > 0
          ? route.fulfill({
              status: 503,
              json: { detail: "Synthetic save failure" },
            })
          : route.fulfill({ status: 201, json: entry })
      }
      state.sources.push(url.searchParams.get("source"))
      return route.fulfill({
        json: {
          entries: state.entries,
          total: state.entries.length,
          limit: 25,
          offset: 0,
        },
      })
    }
    if (request.method() === "DELETE") {
      state.deleted.push(url.pathname)
      state.entries = []
      return route.fulfill({ status: 204 })
    }
    return route.fulfill({
      status: 503,
      json: { detail: "Other synthetic panels unavailable" },
    })
  })
  return state
}

for (const viewport of [
  { width: 1280, height: 800 },
  { width: 390, height: 780 },
]) {
  test(`adds a transaction and keeps the draft at ${viewport.width}px`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport)
    const state = await mockLedger(page)
    await page.goto("/?page=history")
    await page.getByRole("button", { name: "Add transaction" }).click()
    const dialog = page.getByRole("dialog", { name: "Add transaction" })
    const save = dialog.getByRole("button", { name: "Save transaction" })
    await expect(save).toBeDisabled()
    await dialog.getByLabel("Value date").fill("2026-04-24")
    await dialog.getByLabel("Amount (EUR)").fill("4,505")
    await dialog.getByLabel("Description").fill("Synthetic cash coffee")
    await expect(save).toBeDisabled()
    await dialog.getByLabel("Amount (EUR)").fill("4,50")
    await dialog.getByRole("button", { name: "Close" }).click()
    await page.getByRole("button", { name: "Add transaction" }).click()
    await expect(dialog.getByLabel("Amount (EUR)")).toHaveValue("4,50")
    await save.click()
    await expect(dialog.getByRole("alert")).toHaveText("Synthetic save failure")
    await save.click()
    await expect(dialog).toBeHidden()
    await expect(page.getByText("Transaction added.")).toBeVisible()
    expect(state.saved).toHaveLength(2)
    expect(state.saved[1]).toEqual(state.saved[0])
    expect(state.saved[0]).toMatchObject({
      amount: "4.50",
      account_id: "default",
      direction: "expense",
      counterparty: null,
      category_id: null,
      is_internal_transfer: false,
    })
  })
}

test("marks, filters and deletes a manual transaction", async ({ page }) => {
  const state = await mockLedger(page)
  await page.goto("/?page=history")
  const table = page.getByRole("table", { name: "Saved transactions" })
  await expect(table.getByText("Manual", { exact: true })).toBeVisible()
  await selectOption(
    page.locator("#view-history").getByLabel("Source"),
    "Manual"
  )
  await expect.poll(() => state.sources.at(-1)).toBe("manual")
  await table
    .getByRole("button", { name: "Actions for Synthetic cash coffee" })
    .click()
  await page
    .getByRole("dialog", { name: "Edit transaction" })
    .getByRole("button", { name: "Delete" })
    .click()
  await page
    .getByRole("dialog", { name: "Delete transaction" })
    .getByRole("button", { name: "Delete transaction" })
    .click()
  await expect(
    page.getByText("No saved transactions match this view.")
  ).toBeVisible()
})

test("deletes an imported transaction after a permanent-deletion warning", async ({
  page,
}) => {
  const state = await mockLedger(page)
  state.entries = [
    { ...entry, id: "imported-1", namen: "Synthetic shop", source: "imported" },
  ]
  await page.goto("/?page=history")
  const table = page.getByRole("table", { name: "Saved transactions" })
  await table
    .getByRole("button", { name: "Actions for Synthetic shop" })
    .click()
  await page
    .getByRole("dialog", { name: "Edit transaction" })
    .getByRole("button", { name: "Delete" })
    .click()
  const dialog = page.getByRole("dialog", { name: "Delete transaction" })
  await expect(dialog).toContainText("permanently deletes")
  await expect(dialog).toContainText("will not add it back")
  await dialog.getByRole("button", { name: "Delete transaction" }).click()
  await expect(
    page.getByText("No saved transactions match this view.")
  ).toBeVisible()
  expect(state.deleted).toEqual(["/api/ledger/transactions/imported-1"])
})
