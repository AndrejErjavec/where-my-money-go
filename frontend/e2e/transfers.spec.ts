import { selectOption, selectLabel } from "./select"
import { expect, test } from "@playwright/test"

test("unified tag review keeps transfer drafts after failures and rejects unsafe Undo", async ({
  page,
}) => {
  const entry = {
    id: "synthetic",
    account_id: "default",
    account_number: "TEST-ACCOUNT",
    transaction_date: "2026-04-24",
    booking_date: null,
    direction: "expense",
    amount: "12.34",
    currency: "EUR",
    namen: "prenos na račun",
    counterparty: null,
    tag: null,
    tag_stale: false,
    is_internal_transfer: false,
    transfer_revision: 0,
  }
  const group = {
    id: "group",
    namen: entry.namen,
    direction: "expense",
    counterparty: null,
    category: "Unknown",
    reviewed: false,
    needs_review: true,
    accepted_from_ai: false,
    count: 1,
    transfer: false,
    revision: "r0",
  }
  let attempts = 0
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === "/api/ledger/review/groups")
      return route.fulfill({
        json: {
          entries: [group],
          total: 1,
          limit: 50,
          offset: 0,
          categories: ["Unknown"],
          taxonomy_version: "version",
          accounts: [],
        },
      })
    if (path === "/api/ledger/dashboard")
      return route.fulfill({
        json: {
          transactions: { entries: [entry], total: 1, limit: 25, offset: 0 },
          income: "0.00",
          expenses: "0.00",
          currency: "EUR",
          categories: [],
        },
      })
    if (path === "/api/ledger/transactions")
      return route.fulfill({
        json: { entries: [entry], total: 1, limit: 25, offset: 0 },
      })
    if (path === "/api/ledger/review/changes") {
      attempts++
      expect(route.request().postDataJSON()).toEqual({
        taxonomy_version: "version",
        edits: [{ id: "group", revision: "r0", transfer: true, transfers: [] }],
      })
      if (attempts === 1)
        return route.fulfill({
          status: 503,
          json: { detail: "Synthetic save failure." },
        })
      entry.is_internal_transfer = true
      group.transfer = true
      group.revision = "r1"
      return route.fulfill({ json: { batch_id: "batch", saved: 1 } })
    }
    if (path.endsWith("/undo"))
      return route.fulfill({
        status: 409,
        json: { detail: "A newer transfer decision prevents Undo." },
      })
    return route.fulfill({
      status: 503,
      json: { detail: "Other synthetic panels unavailable" },
    })
  })
  await page.goto("/")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    page.getByRole("heading", { name: "Review account transfers", exact: true })
  ).toHaveCount(0)
  const review = page.getByRole("region", {
    name: "Review transaction tags",
    exact: true,
  })
  const mark = review.getByRole("combobox", {
    name: "Between my own accounts for prenos na račun",
    exact: true,
  })
  await selectOption(mark, "yes")
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(mark.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("yes")
  )
  await review.getByRole("button", { name: /Save changes \(1 groups/ }).click()
  await expect(review.getByRole("status").last()).toContainText(
    "Synthetic save failure. Your unsaved edits have been kept."
  )
  await expect(mark.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("yes")
  )
  await review.getByRole("button", { name: /Save changes \(1 groups/ }).click()
  await expect(
    review.getByRole("button", { name: "Undo last save", exact: true })
  ).toBeEnabled()
  await review
    .getByRole("button", { name: "Undo last save", exact: true })
    .click()
  await expect(review.getByRole("status").last()).toHaveText(
    "A newer transfer decision prevents Undo."
  )
  await expect(mark.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("yes")
  )
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  const saved = page.getByRole("table", {
    name: "Dashboard transactions",
    exact: true,
  })
  await expect(
    saved.getByText("Internal transfer")
  ).toBeVisible()
  await expect(saved.getByRole("button", { name: /transfer/i })).toHaveCount(0)
})
