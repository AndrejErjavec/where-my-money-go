import { selectOption, selectLabel } from "./select"
import { expect, test } from "@playwright/test"

for (const width of [1280, 390]) {
  test(`transaction renaming preserves drafts after failures and conflicts at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 })
    const entry = {
      id: "synthetic",
      account_id: "default",
      account_number: "TEST-ACCOUNT",
      transaction_date: "2026-04-24",
      booking_date: null,
      direction: "expense",
      amount: "12.34",
      currency: "EUR",
      namen: "Synthetic bank purpose",
      counterparty: "Synthetic merchant",
      tag: null,
      tag_stale: false,
      display_name: null as string | null,
      name_revision: 0,
    }
    let attempts = 0
    await page.route("**/api/**", async (route) => {
      const path = new URL(route.request().url()).pathname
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
      if (path === "/api/ledger/transactions") {
        return route.fulfill({
          json: { entries: [entry], total: 1, limit: 25, offset: 0 },
        })
      }
      if (path.endsWith("/synthetic/name")) {
        const body = route.request().postDataJSON()
        attempts++
        if (attempts === 1)
          return route.fulfill({
            status: 503,
            json: { detail: "Synthetic save failure" },
          })
        if (attempts === 2) {
          entry.display_name = "Changed in another tab"
          entry.name_revision++
          return route.fulfill({
            status: 409,
            json: {
              detail:
                "Transaction name changed; reload the current name before saving again.",
            },
          })
        }
        expect(body.expected_revision).toBe(entry.name_revision)
        entry.display_name = body.display_name
        entry.name_revision++
        return route.fulfill({
          json: {
            transaction_id: entry.id,
            display_name: entry.display_name,
            name_revision: entry.name_revision,
          },
        })
      }
      return route.fulfill({
        status: 503,
        json: { detail: "Other synthetic panels unavailable" },
      })
    })
    await page.goto("/")
    if (width < 768)
      await page
        .getByRole("button", { name: "Toggle Sidebar", exact: true })
        .click()
    await page.getByRole("button", { name: "Dashboard", exact: true }).click()
    await expect(
      page.getByRole("dialog", {
        name: "Sidebar",
        exact: true,
        includeHidden: true,
      })
    ).toHaveCount(0)
    const rename = page.getByRole("button", {
      name: "Actions for Synthetic bank purpose",
      exact: true,
    })
    await rename.focus()
    await page.keyboard.press("Enter")
    await expect(
      page.getByRole("menuitem", { name: "Reassign category", exact: true })
    ).toBeVisible()
    await page.getByRole("menuitem", { name: "Rename", exact: true }).click()
    const dialog = page.getByRole("dialog", {
      name: "Rename transaction",
      exact: true,
    })
    const input = dialog.getByLabel("Transaction name", { exact: true })
    await expect(input).toBeFocused()
    await input.fill("Weekly groceries")
    await dialog.getByRole("button", { name: "Save name", exact: true }).click()
    await expect(dialog.getByRole("alert")).toHaveText("Synthetic save failure")
    await expect(input).toHaveValue("Weekly groceries")
    await dialog.getByRole("button", { name: "Save name", exact: true }).click()
    await expect(dialog.getByRole("alert")).toContainText(
      "Transaction name changed"
    )
    await dialog
      .getByRole("button", { name: "Reload current name", exact: true })
      .click()
    await expect(
      dialog.getByText("Current name: Changed in another tab", { exact: true })
    ).toBeVisible()
    await expect(input).toHaveValue("Weekly groceries")
    await page.screenshot({
      path: test.info().outputPath(`rename-${width}.png`),
      fullPage: true,
    })
    const bounds = await dialog.boundingBox()
    expect(bounds).not.toBeNull()
    expect(bounds!.x).toBeGreaterThanOrEqual(0)
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width)
    await dialog.getByRole("button", { name: "Save name", exact: true }).click()
    await expect(dialog).toBeHidden()
    const savedRename = page.getByRole("button", {
      name: "Actions for Weekly groceries",
      exact: true,
    })
    await expect(savedRename).toBeVisible()
    await expect(
      page.getByText("Original: Synthetic bank purpose", { exact: true })
    ).toBeVisible()
    await savedRename.click()
    await page.getByRole("menuitem", { name: "Rename", exact: true }).click()
    await input.fill("Discard this edit")
    await page.keyboard.press("Escape")
    await expect(dialog).toBeHidden()
    await expect(savedRename).toBeFocused()
    await savedRename.click()
    await page.getByRole("menuitem", { name: "Rename", exact: true }).click()
    await expect(input).toHaveValue("Weekly groceries")
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click()
    await expect(dialog).toBeHidden()
    await savedRename.click()
    await page.getByRole("menuitem", { name: "Rename", exact: true }).click()
    await dialog
      .getByRole("button", { name: "Restore original name", exact: true })
      .click()
    await expect(dialog).toBeHidden()
    await expect(rename).toBeVisible()
    await expect(
      page.getByText("Original: Synthetic bank purpose", { exact: true })
    ).toHaveCount(0)
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth
      )
    ).toBe(true)
  })
}

for (const width of [1280, 390]) {
  test(`actions menu reassigns an exact category group safely at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 })
    const entry = {
      id: "synthetic",
      account_id: "default",
      account_number: "TEST-ACCOUNT",
      transaction_date: "2026-04-24",
      booking_date: null,
      direction: "expense",
      amount: "12.34",
      currency: "EUR",
      namen: "Synthetic bank purpose",
      counterparty: null,
      tag: null,
      tag_stale: false,
    }
    const group = {
      id: "group",
      namen: entry.namen,
      direction: entry.direction,
      counterparty: null,
      category: "Unknown",
      transfer: false,
      reviewed: false,
      needs_review: true,
      accepted_from_ai: false,
      count: 3,
      revision: "r1",
    }
    let scopeUnavailable = true
    let saves = 0
    let undos = 0
    await page.route("**/api/**", async (route) => {
      const path = new URL(route.request().url()).pathname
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
          json: {
            entries: [entry],
            total: 1,
            offset: 0,
            limit: 25,
          },
        })
      if (path.endsWith("/category-context")) {
        if (scopeUnavailable)
          return route.fulfill({
            status: 503,
            json: { detail: "Scope unavailable" },
          })
        return route.fulfill({
          json: {
            group,
            categories: ["Unknown", "Bank fees"],
            taxonomy_version: "v1",
          },
        })
      }
      if (path === "/api/ledger/review/changes") {
        saves++
        expect(route.request().postDataJSON()).toEqual({
          taxonomy_version: "v1",
          edits: [
            {
              id: "group",
              revision: saves === 1 ? "r1" : "r2",
              category: "Bank fees",
            },
          ],
        })
        if (saves === 1) {
          group.count = 4
          group.revision = "r2"
          return route.fulfill({
            status: 409,
            json: { detail: "Group changed; reload the scope." },
          })
        }
        return route.fulfill({ json: { batch_id: "batch", saved: 1 } })
      }
      if (path === "/api/ledger/review/changes/batch/undo") {
        undos++
        if (undos === 1)
          return route.fulfill({
            status: 409,
            json: { detail: "A newer category decision prevents Undo." },
          })
        return route.fulfill({ json: { batch_id: "batch", saved: 1 } })
      }
      return route.fulfill({
        status: 503,
        json: { detail: "Other synthetic panels unavailable" },
      })
    })
    await page.goto("/")
    if (width < 768)
      await page
        .getByRole("button", { name: "Toggle Sidebar", exact: true })
        .click()
    await page.getByRole("button", { name: "Dashboard", exact: true }).click()
    await expect(
      page.getByRole("dialog", {
        name: "Sidebar",
        exact: true,
        includeHidden: true,
      })
    ).toHaveCount(0)
    const actions = page.getByRole("button", {
      name: "Actions for Synthetic bank purpose",
      exact: true,
    })
    await actions.focus()
    await page.keyboard.press("Enter")
    await expect(
      page.getByRole("menuitem", { name: "Rename", exact: true })
    ).toBeVisible()
    await expect(
      page.getByRole("menuitem", { name: "Reassign category", exact: true })
    ).toBeVisible()
    await page.screenshot({
      path: test.info().outputPath(`actions-menu-${width}.png`),
      fullPage: true,
    })
    await page.keyboard.press("ArrowDown")
    await page.keyboard.press("Enter")
    const dialog = page.getByRole("dialog", {
      name: "Reassign category",
      exact: true,
    })
    await expect(dialog.getByRole("alert")).toHaveText("Scope unavailable")
    scopeUnavailable = false
    await dialog
      .getByRole("button", { name: "Reload category and scope", exact: true })
      .click()
    const category = dialog.getByLabel("Category", { exact: true })
    await selectOption(category, "Bank fees")
    await dialog
      .getByRole("button", { name: "Save category", exact: true })
      .click()
    await expect(dialog.getByRole("alert")).toContainText("Group changed")
    await expect(category.locator('[data-slot="select-value"]')).toHaveText(
      selectLabel("Bank fees")
    )
    await dialog
      .getByRole("button", { name: "Reload category and scope", exact: true })
      .click()
    await expect(category.locator('[data-slot="select-value"]')).toHaveText(
      selectLabel("Bank fees")
    )
    await page.screenshot({
      path: test.info().outputPath(`category-popup-${width}.png`),
      fullPage: true,
    })
    await dialog
      .getByRole("button", { name: "Save category", exact: true })
      .click()
    await expect(dialog.getByRole("status")).toHaveText(
      "Category saved for 4 matching transactions."
    )
    await dialog
      .getByRole("button", { name: "Undo category change", exact: true })
      .click()
    await expect(dialog.getByRole("alert")).toContainText(
      "A newer category decision prevents Undo."
    )
    await dialog
      .getByRole("button", { name: "Undo category change", exact: true })
      .click()
    await expect(dialog.getByRole("status")).toHaveText(
      "Previous category decisions restored."
    )
    await dialog.getByRole("button", { name: "Done", exact: true }).click()
    await expect(dialog).toBeHidden()
    await expect(actions).toBeFocused()
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth
      )
    ).toBe(true)
  })
}

test("reassign dialog marks one transaction as an internal transfer with Undo", async ({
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
    namen: "Synthetic bank purpose",
    counterparty: null,
    tag: null,
    tag_stale: false,
    is_internal_transfer: false,
    transfer_revision: 0,
  }
  const group = {
    id: "group",
    namen: entry.namen,
    direction: entry.direction,
    counterparty: null,
    category: "Unknown",
    transfer: false,
    reviewed: false,
    needs_review: true,
    accepted_from_ai: false,
    count: 1,
    revision: "r1",
  }
  const bodies: unknown[] = []
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname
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
        json: { entries: [entry], total: 1, offset: 0, limit: 25 },
      })
    if (path.endsWith("/category-context"))
      return route.fulfill({
        json: { group, categories: ["Unknown"], taxonomy_version: "v1" },
      })
    if (path === "/api/ledger/transactions/synthetic/transfer") {
      bodies.push(route.request().postDataJSON())
      entry.is_internal_transfer = !entry.is_internal_transfer
      entry.transfer_revision++
      return route.fulfill({
        json: {
          batch_id: "tb",
          transaction_id: "synthetic",
          is_internal_transfer: entry.is_internal_transfer,
          transfer_revision: entry.transfer_revision,
        },
      })
    }
    if (path === "/api/ledger/transfer-changes/tb/undo") {
      entry.is_internal_transfer = false
      entry.transfer_revision++
      return route.fulfill({
        json: {
          batch_id: null,
          transaction_id: "synthetic",
          is_internal_transfer: false,
          transfer_revision: entry.transfer_revision,
        },
      })
    }
    return route.fulfill({ json: {} })
  })
  await page.goto("/")
  await page.getByRole("button", { name: "Dashboard" }).first().click()
  await page
    .getByRole("button", {
      name: "Actions for Synthetic bank purpose",
      exact: true,
    })
    .click()
  await page
    .getByRole("menuitem", { name: "Reassign category", exact: true })
    .click()
  const dialog = page.getByRole("dialog", { name: "Reassign category" })
  await dialog
    .getByRole("button", { name: "Mark as internal transfer", exact: true })
    .click()
  await expect(dialog.getByText("Marked as internal transfer.")).toBeVisible()
  expect(bodies).toEqual([{ is_internal_transfer: true, expected_revision: 0 }])
  await dialog
    .getByRole("button", { name: "Undo transfer change", exact: true })
    .click()
  await expect(
    dialog.getByText("Previous transfer state restored.")
  ).toBeVisible()
  await expect(
    dialog.getByRole("button", { name: "Mark as internal transfer" })
  ).toBeVisible()
})
