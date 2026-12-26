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
      if (path.endsWith("/category-context"))
        return route.fulfill({
          json: {
            group: {
              id: "group",
              namen: entry.namen,
              direction: entry.direction,
              counterparty: entry.counterparty,
              category: null,
              transfer: false,
              reviewed: false,
              needs_review: true,
              accepted_from_ai: false,
              count: 1,
              revision: "r1",
            },
            categories: ["Unknown"],
            taxonomy_version: "v1",
          },
        })
      if (path === "/api/ledger/transactions/synthetic") {
        const body = route.request().postDataJSON()
        expect(body.category).toBeNull()
        expect(body.transfer).toBeNull()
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
        expect(body.name.expected_revision).toBe(entry.name_revision)
        entry.display_name = body.name.display_name
        entry.name_revision++
        return route.fulfill({ json: { id: entry.id } })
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
    await expect(page.getByRole("menuitem")).toHaveText([
      "Edit",
      "Returns",
      "Delete",
    ])
    await page.keyboard.press("Enter")
    const dialog = page.getByRole("dialog", {
      name: "Edit transaction",
      exact: true,
    })
    const input = dialog.getByLabel("Transaction name", { exact: true })
    const save = dialog.getByRole("button", { name: "Save changes" })
    const remove = dialog.getByRole("button", { name: "Delete", exact: true })
    await expect(input).toBeFocused()
    await expect(save).toBeDisabled()
    await input.fill("Weekly groceries")
    await expect(remove).toBeDisabled()
    await input.fill("Synthetic bank purpose")
    await expect(save).toBeDisabled()
    await input.fill("Weekly groceries")
    await save.click()
    await expect(dialog.getByRole("alert")).toHaveText("Synthetic save failure")
    await expect(input).toHaveValue("Weekly groceries")
    await save.click()
    await expect(dialog.getByRole("alert")).toContainText(
      "Transaction name changed"
    )
    await dialog
      .getByRole("button", { name: "Reload saved values", exact: true })
      .click()
    await expect(dialog.getByRole("alert")).toHaveCount(0)
    await expect(input).toHaveValue("Weekly groceries")
    await page.screenshot({
      path: test.info().outputPath(`rename-${width}.png`),
      fullPage: true,
    })
    const bounds = await dialog.boundingBox()
    expect(bounds).not.toBeNull()
    expect(bounds!.x).toBeGreaterThanOrEqual(0)
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width)
    await save.click()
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
    await page.getByRole("menuitem", { name: "Edit", exact: true }).click()
    await input.fill("Discard this edit")
    await page.keyboard.press("Escape")
    await expect(dialog).toBeHidden()
    await expect(savedRename).toBeFocused()
    await savedRename.click()
    await page.getByRole("menuitem", { name: "Edit", exact: true }).click()
    await expect(input).toHaveValue("Weekly groceries")
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click()
    await expect(dialog).toBeHidden()
    await savedRename.click()
    await page.getByRole("menuitem", { name: "Edit", exact: true }).click()
    await dialog
      .getByRole("button", { name: "Restore original name", exact: true })
      .click()
    await save.click()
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
  test(`edit popup reassigns an exact category group safely at ${width}px`, async ({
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
      if (path === "/api/ledger/transactions/synthetic") {
        saves++
        expect(route.request().postDataJSON()).toEqual({
          name: null,
          category: {
            category: "Bank fees",
            group_revision: saves === 1 ? "r1" : "r2",
            taxonomy_version: "v1",
          },
          transfer: null,
        })
        if (saves === 1) {
          group.count = 4
          group.revision = "r2"
          return route.fulfill({
            status: 409,
            json: { detail: "Group changed; reload the scope." },
          })
        }
        return route.fulfill({ json: { id: entry.id } })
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
    await expect(page.getByRole("menuitem")).toHaveText([
      "Edit",
      "Returns",
      "Delete",
    ])
    await page.keyboard.press("Enter")
    const dialog = page.getByRole("dialog", {
      name: "Edit transaction",
      exact: true,
    })
    await expect(dialog.getByRole("alert")).toHaveText("Scope unavailable")
    scopeUnavailable = false
    const reload = dialog.getByRole("button", {
      name: "Reload saved values",
      exact: true,
    })
    await reload.click()
    const category = dialog.getByLabel("Category", { exact: true })
    const save = dialog.getByRole("button", { name: "Save changes" })
    await expect(save).toBeDisabled()
    await selectOption(category, "Bank fees")
    await save.click()
    await expect(dialog.getByRole("alert")).toContainText("Group changed")
    await expect(category.locator('[data-slot="select-value"]')).toHaveText(
      selectLabel("Bank fees")
    )
    await reload.click()
    await expect(
      dialog.getByText(
        "Applies to all 4 matching transactions and future ones."
      )
    ).toBeVisible()
    await expect(category.locator('[data-slot="select-value"]')).toHaveText(
      selectLabel("Bank fees")
    )
    await page.screenshot({
      path: test.info().outputPath(`category-popup-${width}.png`),
      fullPage: true,
    })
    await save.click()
    await expect(dialog).toBeHidden()
    await expect(actions).toBeFocused()
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth
      )
    ).toBe(true)
  })
}

test("edit popup saves a name and transfer marker in one request", async ({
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
    // Padding as the bank exports it must not count as an edit.
    namen: "Synthetic bank purpose ",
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
    if (path === "/api/ledger/transactions/synthetic") {
      bodies.push(route.request().postDataJSON())
      return route.fulfill({ json: { id: entry.id } })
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
  await page.getByRole("menuitem", { name: "Edit", exact: true }).click()
  const dialog = page.getByRole("dialog", { name: "Edit transaction" })
  const save = dialog.getByRole("button", { name: "Save changes" })
  const transfer = dialog.getByRole("checkbox", { name: /Internal transfer/ })
  await expect(save).toBeDisabled()
  await transfer.click()
  await transfer.click()
  await expect(save).toBeDisabled()
  await dialog.getByLabel("Transaction name").fill("Savings")
  await dialog.getByRole("checkbox", { name: /Internal transfer/ }).click()
  await dialog.getByRole("button", { name: "Save changes" }).click()
  await expect(dialog).toBeHidden()
  expect(bodies).toEqual([
    {
      name: { display_name: "Savings", expected_revision: 0 },
      category: null,
      transfer: { is_internal_transfer: true, expected_revision: 0 },
    },
  ])
  await page
    .getByRole("button", {
      name: "Actions for Synthetic bank purpose",
      exact: true,
    })
    .click()
  await page.getByRole("menuitem", { name: "Edit", exact: true }).click()
  await dialog.getByRole("button", { name: "Delete", exact: true }).click()
  await expect(
    page.getByRole("dialog", { name: "Delete transaction" })
  ).toBeVisible()
})
