import { selectOption, selectLabel } from "./select"
import { resolve } from "node:path"
import { readFile } from "node:fs/promises"
import { expect, test } from "@playwright/test"
import { parseHistory } from "../src/lib/ledger-api"

test("real ledger import, retry, deduplication and filtered dashboard survive reload", async ({
  page,
}) => {
  // Vite proxies directly to the owned API fixture; multipart bytes stay intact.
  await page.goto("/")
  const file = resolve(
    import.meta.dirname,
    "../../tests/fixtures/bank-export.csv"
  )
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles(file)
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText("2 transactions saved · 0 tagged · 2 awaiting tagging")
  ).toBeVisible()
  await expect(
    page.getByText(
      "Classification failed; imported transactions and completed batches remain saved.",
      { exact: true }
    )
  ).toBeVisible()
  await page.getByRole("button", { name: "Continue AI tagging" }).click()
  await expect(
    page.getByText("2 transactions saved · 2 tagged · 0 awaiting tagging")
  ).toBeVisible()
  await page.getByRole("button", { name: "View", exact: true }).click()
  const history = page.getByRole("table", {
    name: "Saved transactions",
    exact: true,
  })
  await expect(
    history.getByText("Synthetic shop REST 2", { exact: true })
  ).toBeVisible()
  await expect(history.getByText("12.34 EUR", { exact: false })).toBeVisible()
  await expect(history.getByText("Bank fees", { exact: true })).toHaveCount(2)
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles({
    name: "renamed.csv",
    mimeType: "text/csv",
    buffer: await readFile(file),
  })
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText(
      "This CSV was already imported. No duplicate transactions were added."
    )
  ).toBeVisible()
  await page.getByRole("button", { name: "View", exact: true }).click()
  await expect(
    page.getByText("1–2 of 2 transactions", { exact: true })
  ).toBeVisible()
  await page.getByRole("button", { name: "Import", exact: true }).click()
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles({
    name: "overlap.csv",
    mimeType: "text/csv",
    buffer: Buffer.concat([
      await readFile(file),
      Buffer.from(
        "1;;TEST-ACCOUNT;14.04.2026;11.4.2026;;2,50;EUR;Synthetic cafe;;;;Synthetic cafe;;;;;\r\n"
      ),
    ]),
  })
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText("Saved 1 new transactions; linked 2 existing transactions.")
  ).toBeVisible()
  await expect(
    page.getByText("3 transactions saved · 3 tagged · 0 awaiting tagging")
  ).toBeVisible()
  await page.reload()
  await page.getByRole("button", { name: "View", exact: true }).click()
  await expect(
    page.getByText("1–3 of 3 transactions", { exact: true })
  ).toBeVisible()
  await page.screenshot({
    path: test.info().outputPath("ledger-real-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page
    .getByRole("button", { name: "Refresh history", exact: true })
    .scrollIntoViewIfNeeded()
  await page.screenshot({
    path: test.info().outputPath("ledger-real-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true)
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "50.00 EUR"
  )
  // Names persist independently from bank descriptions, tag rules and import identity.
  await page.getByRole("button", { name: "View", exact: true }).click()
  await history
    .getByRole("button", {
      name: "Actions for Synthetic shop REST 2",
      exact: true,
    })
    .click()
  await page.getByRole("menuitem", { name: "Rename", exact: true }).click()
  const renameDialog = page.getByRole("dialog", {
    name: "Rename transaction",
    exact: true,
  })
  await renameDialog
    .getByLabel("Transaction name", { exact: true })
    .fill("Weekly groceries")
  await renameDialog
    .getByRole("button", { name: "Save name", exact: true })
    .click()
  await expect(renameDialog).toBeHidden()
  await expect(
    history.getByText("Weekly groceries", { exact: true })
  ).toBeVisible()
  await expect(
    history.getByText("Original: Synthetic shop REST 2", { exact: true })
  ).toBeVisible()
  await page.reload()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  const namedList = page.getByRole("table", {
    name: "Dashboard transactions",
    exact: true,
  })
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("Weekly groceries")
  await expect(namedList.getByRole("row")).toHaveCount(2)
  await expect(
    namedList.getByText("Weekly groceries", { exact: true })
  ).toBeVisible()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("Synthetic shop REST 2")
  await expect(namedList.getByRole("row")).toHaveCount(2)
  await expect(
    namedList.getByText("Weekly groceries", { exact: true })
  ).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await namedList
    .getByRole("button", { name: "Actions for Weekly groceries", exact: true })
    .click()
  await page.getByRole("menuitem", { name: "Rename", exact: true }).click()
  await expect(
    renameDialog.getByLabel("Transaction name", { exact: true })
  ).toHaveValue("Weekly groceries")
  await page.screenshot({
    path: test.info().outputPath("rename-real-mobile.png"),
    fullPage: true,
  })
  await renameDialog
    .getByRole("button", { name: "Restore original name", exact: true })
    .click()
  await expect(renameDialog).toBeHidden()
  await expect(
    namedList.getByRole("button", {
      name: "Actions for Synthetic shop REST 2",
      exact: true,
    })
  ).toBeVisible()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("Weekly groceries")
  await expect(
    page.getByText("No transactions match these filters.")
  ).toBeVisible()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("")
  await page.setViewportSize({ width: 1280, height: 900 })
  await namedList
    .getByRole("button", {
      name: "Actions for Synthetic shop REST 2",
      exact: true,
    })
    .click()
  await page
    .getByRole("menuitem", { name: "Reassign category", exact: true })
    .click()
  const categoryDialog = page.getByRole("dialog", {
    name: "Reassign category",
    exact: true,
  })
  await expect(
    categoryDialog.getByText(/Applies to 1 matching saved transactions/)
  ).toBeVisible()
  await selectOption(
    categoryDialog.getByLabel("Category", { exact: true }),
    "Unknown"
  )
  await categoryDialog
    .getByRole("button", { name: "Save category", exact: true })
    .click()
  await expect(categoryDialog.getByRole("status")).toContainText(
    "Category saved for 1 matching transactions."
  )
  // The dialog makes the background list inert until Done; check the saved API
  // state here, then verify the visible list after Undo closes the dialog.
  const assigned = parseHistory(
    await (await page.request.get("/api/ledger/transactions")).json()
  ).entries.find((entry) => entry.namen === "Synthetic shop REST 2")
  expect(assigned?.tag?.category_name).toBe("Unknown")
  expect(assigned?.tag?.reviewed).toBe(true)
  await categoryDialog
    .getByRole("button", { name: "Undo category change", exact: true })
    .click()
  await expect(categoryDialog.getByRole("status")).toHaveText(
    "Previous category decisions restored."
  )
  await categoryDialog
    .getByRole("button", { name: "Done", exact: true })
    .click()
  await expect(categoryDialog).toBeHidden()
  await expect(
    namedList.getByRole("row").filter({ hasText: "Synthetic shop REST 2" })
  ).toContainText("Bank fees")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "14.84 EUR"
  )
  await page
    .getByRole("button", {
      name: "Expenses: Bank fees, 14.84 EUR",
      exact: true,
    })
    .click()
  const categoryPage = page.getByRole("region", {
    name: "Category transactions",
    exact: true,
  })
  await expect(
    categoryPage.getByText("1–2 of 2 matching transactions")
  ).toBeVisible()
  expect(new URL(page.url()).searchParams.get("direction")).toBe("expense")
  await expect(categoryPage.getByRole("table")).not.toContainText(
    "Synthetic refund"
  )
  await page.reload()
  await expect(
    categoryPage.getByText("1–2 of 2 matching transactions")
  ).toBeVisible()
  await page
    .getByRole("button", { name: "Back to dashboard", exact: true })
    .click()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("refund")
  await expect(
    page
      .getByRole("table", { name: "Dashboard transactions", exact: true })
      .getByRole("row")
  ).toHaveCount(2)
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "14.84 EUR"
  )
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "50.00 EUR"
  )
  await selectOption(page.getByLabel("Period", { exact: true }), "custom")
  await page.getByLabel("Dashboard to date", { exact: true }).fill("2026-04-09")
  await expect(
    page.getByText("No transactions match these filters.")
  ).toBeVisible()
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "12.34 EUR"
  )
  const dashboardList = page.getByRole("table", {
    name: "Dashboard transactions",
    exact: true,
  })
  const sort = page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Sort transactions", { exact: true })
  await selectOption(sort, "amount_desc")
  await expect(dashboardList.getByRole("row").nth(1)).toContainText(
    "Synthetic shop REST 2"
  )
  await selectOption(page.getByLabel("Period", { exact: true }), "all")
  for (const [value, first] of [
    ["amount_asc", "Synthetic cafe"],
    ["amount_desc", "Synthetic refund"],
    ["date_asc", "Synthetic shop REST 2"],
    ["date_desc", "Synthetic cafe"],
  ]) {
    await selectOption(sort, value)
    await expect(dashboardList.getByRole("row").nth(1)).toContainText(first)
  }
  await page.screenshot({
    path: test.info().outputPath("list-sort-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await selectOption(sort, "amount_asc")
  await expect(dashboardList.getByRole("row").nth(1)).toContainText(
    "Synthetic cafe"
  )
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("merchant")
  await expect(dashboardList.getByRole("row")).toHaveCount(3)
  await expect(dashboardList.getByRole("row").nth(1)).toContainText(
    "Synthetic shop REST 2"
  )
  await expect(sort.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("amount_asc")
  )
  await page
    .getByRole("region", { name: "Matching transactions", exact: true })
    .getByLabel("Search transactions", { exact: true })
    .fill("")
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "14.84 EUR"
  )
  await page.screenshot({
    path: test.info().outputPath("dashboard-real-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
  // Unified review edits cached category rules and transfer markers in one save.
  await page.setViewportSize({ width: 1280, height: 900 })
  await expect(
    dashboardList.getByRole("button", { name: /transfer/i })
  ).toHaveCount(0)
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    page.getByRole("heading", { name: "Review account transfers", exact: true })
  ).toHaveCount(0)
  await expect(page.getByLabel("Reviewed CSV", { exact: true })).toHaveCount(0)
  await expect(page.getByLabel("File", { exact: true })).toHaveCount(0)
  await page
    .getByRole("button", { name: "All transactions", exact: true })
    .click()
  const review = page.getByRole("region", {
    name: "Review transaction tags",
    exact: true,
  })
  const groups = page.getByRole("table", {
    name: "Transaction tag groups",
    exact: true,
  })
  const shopRow = groups
    .getByRole("row")
    .filter({ hasText: "Synthetic shop REST 2" })
  const shopTransfer = shopRow.getByRole("combobox", {
    name: "Between my own accounts for Synthetic shop REST 2",
    exact: true,
  })
  await selectOption(shopTransfer, "yes")
  await selectOption(
    shopRow.getByRole("combobox", {
      name: "Tag for Synthetic shop REST 2",
      exact: true,
    }),
    "Bank fees"
  )
  await review.getByRole("button", { name: /Save changes \(1 groups/ }).focus()
  await page.keyboard.press("Enter")
  await expect(
    review.getByText("Saved 1 groups.", { exact: false })
  ).toBeVisible()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "2.50 EUR"
  )
  await expect(dashboardList.getByText("Internal transfer")).toBeVisible()
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await review
    .getByRole("button", { name: "Undo last save", exact: true })
    .click()
  await expect(
    review.getByText("Restored 1 previous group decisions.")
  ).toBeVisible()
  await expect(shopTransfer.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("no")
  )
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "14.84 EUR"
  )
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await selectOption(shopTransfer, "yes")
  await review.getByRole("button", { name: /Save changes \(1 groups/ }).click()
  await expect(
    review.getByText("Saved 1 groups.", { exact: false })
  ).toBeVisible()
  await page.reload()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "2.50 EUR"
  )
  await page.getByRole("button", { name: "View", exact: true }).click()
  await expect(history.getByText("Internal transfer")).toBeVisible()
  await expect(history.getByRole("button", { name: /transfer/i })).toHaveCount(
    0
  )
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await page
    .getByRole("button", { name: "All transactions", exact: true })
    .click()
  await expect(shopTransfer.locator('[data-slot="select-value"]')).toHaveText(
    selectLabel("yes")
  )
  await shopRow
    .getByRole("button", { name: "Details and transactions", exact: true })
    .click()
  await expect(shopRow.getByText("Internal transfer")).toBeVisible()
  await page.screenshot({
    path: test.info().outputPath("unified-review-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await shopTransfer.scrollIntoViewIfNeeded()
  await expect(
    shopRow.getByText("Synthetic shop REST 2", { exact: true }).first()
  ).toBeVisible()
  const nameBounds = await shopRow
    .getByText("Synthetic shop REST 2", { exact: true })
    .first()
    .boundingBox()
  expect(nameBounds).not.toBeNull()
  expect(nameBounds!.width).toBeGreaterThan(0)
  expect(nameBounds!.x).toBeGreaterThanOrEqual(0)
  expect(nameBounds!.x + nameBounds!.width).toBeLessThanOrEqual(390)
  await page.screenshot({
    path: test.info().outputPath("unified-review-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
  await selectOption(shopTransfer, "no")
  await review.getByRole("button", { name: /Save changes \(1 groups/ }).click()
  await expect(
    review.getByText("Saved 1 groups.", { exact: false })
  ).toBeVisible()
  await page.setViewportSize({ width: 1280, height: 900 })
  await selectOption(
    review.getByLabel("Transaction type", { exact: true }),
    "income"
  )
  const refundRow = groups
    .getByRole("row")
    .filter({ hasText: "Synthetic refund" })
  await selectOption(
    refundRow.getByRole("combobox", {
      name: "Between my own accounts for Synthetic refund",
      exact: true,
    }),
    "yes"
  )
  await review.getByRole("button", { name: /Save changes \(1 groups/ }).click()
  await expect(
    review.getByText("Saved 1 groups.", { exact: false })
  ).toBeVisible()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "0.00 EUR"
  )
  await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
    "14.84 EUR"
  )
  await page.getByRole("button", { name: "Review", exact: true }).click()
  await expect(
    review
      .getByLabel("Transaction type", { exact: true })
      .locator('[data-slot="select-value"]')
  ).toHaveText(selectLabel("income"))
  await review
    .getByRole("button", { name: "Undo last save", exact: true })
    .click()
  await expect(
    review.getByText("Restored 1 previous group decisions.")
  ).toBeVisible()
  await page.getByRole("button", { name: "Dashboard", exact: true }).click()
  await expect(page.getByLabel("Total income", { exact: true })).toHaveText(
    "50.00 EUR"
  )
})

test("automatic import deduplication preserves excess occurrences", async ({
  page,
}) => {
  await page.goto("/")
  await page
    .getByRole("checkbox", {
      name: "Use AI for descriptions without a saved tag",
    })
    .uncheck()
  const header =
    "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"
  const shop = "AUTO-DEDUPE;22.04.2026;;0,29;SHOP;EUR;Merchant\n"
  const cafe = "AUTO-DEDUPE;23.04.2026;;2,50;CAFE;EUR;Cafe\n"
  const upload = async (rows: string) => {
    await page.getByLabel("CSV to import", { exact: true }).setInputFiles({
      name: "automatic.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(header + rows),
    })
    await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  }
  await upload(shop)
  await expect(
    page.getByText(
      "Saved 1 new transactions; linked 0 existing transactions.",
      { exact: false }
    )
  ).toBeVisible()
  await upload(shop + shop + cafe)
  await expect(
    page.getByText("Saved 2 new transactions; linked 1 existing transactions.")
  ).toBeVisible()
  await upload(cafe + shop + shop)
  await expect(
    page.getByText("Saved 0 new transactions; linked 3 existing transactions.")
  ).toBeVisible()
  await expect(
    page.getByRole("heading", { name: "Review possible duplicates" })
  ).toHaveCount(0)
  await page.screenshot({
    path: test.info().outputPath("automatic-import-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({
    path: test.info().outputPath("automatic-import-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true)
})

test("review tagging retries failed provider calls without another upload", async ({
  page,
}) => {
  await page.goto("/")
  await page
    .getByRole("checkbox", {
      name: "Use AI for descriptions without a saved tag",
    })
    .uncheck()
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles({
    name: "review-tagging.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\nREVIEW-TAGGING;22.04.2026;;1,00;Synthetic review shop;EUR;Merchant\n"
    ),
  })
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText("1 transactions saved · 0 tagged · 1 awaiting tagging")
  ).toBeVisible()
  await page.getByRole("button", { name: "Review", exact: true }).click()
  const action = page.getByRole("button", {
    name: "Try AI tagging (1 untagged)",
    exact: true,
  })
  await action.click()
  await expect(
    page.getByRole("alert").filter({ hasText: "Tagging error:" })
  ).toBeVisible()
  await action.click()
  await expect(
    page.getByText(
      "Tagging succeeded: 1 API calls; 0 still untagged in these groups.",
      { exact: true }
    )
  ).toBeVisible()
  await expect(
    page.getByRole("button", {
      name: "Try AI tagging (0 untagged)",
      exact: true,
    })
  ).toBeDisabled()
  const response = await page.request.get("/api/ledger/transactions")
  const rows = parseHistory(await response.json()).entries
  expect(rows).toHaveLength(1)
  expect(rows[0].tag?.source).toBe("ai")
})

test("shared transaction filters work against the real ledger API", async ({
  page,
}) => {
  await page.goto("/")
  await page
    .getByRole("checkbox", {
      name: "Use AI for descriptions without a saved tag",
    })
    .uncheck()
  await page.getByLabel("CSV to import", { exact: true }).setInputFiles({
    name: "filters.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\nFILTERS;22.04.2026;;3,00;Synthetic shop;EUR;Merchant\nFILTERS;23.04.2026;;2,50;Synthetic cafe;EUR;Cafe\nFILTERS;24.04.2026;100,00;;Synthetic salary;EUR;Employer\n"
    ),
  })
  await page.getByRole("button", { name: "Import CSV", exact: true }).click()
  await expect(
    page.getByText("3 transactions saved · 0 tagged · 3 awaiting tagging")
  ).toBeVisible()
  await page.getByRole("button", { name: "History", exact: true }).click()
  const history = page.locator("#view-history")
  await selectOption(
    history.getByRole("combobox", { name: "Transaction type", exact: true }),
    "expense"
  )
  await selectOption(
    history.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "amount_asc"
  )
  await history
    .getByRole("searchbox", { name: "Search transactions", exact: true })
    .fill("CAFE")
  await expect(
    history.getByText("1–1 of 1 transactions", { exact: true })
  ).toBeVisible()
  await expect(history.getByRole("table")).toContainText("Synthetic cafe")
  await expect(history.getByRole("table")).not.toContainText("Synthetic salary")
  await page.getByRole("button", { name: "Review", exact: true }).click()
  const review = page.getByRole("region", {
    name: "Review transaction tags",
    exact: true,
  })
  await selectOption(
    review.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "date_asc"
  )
  await expect(review.getByRole("row").nth(1)).toContainText("Synthetic shop")
  await review
    .getByRole("row")
    .filter({ hasText: "Synthetic shop" })
    .getByRole("button", { name: "Details and transactions", exact: true })
    .click()
  const members = page.getByRole("region", {
    name: "Transactions for Synthetic shop",
    exact: true,
  })
  await expect(
    members.getByRole("combobox", { name: "Transaction type", exact: true })
  ).toHaveCount(0)
  await members
    .getByRole("searchbox", { name: "Search transactions", exact: true })
    .fill("Merchant")
  await selectOption(
    members.getByRole("combobox", { name: "Sort transactions", exact: true }),
    "amount_desc"
  )
  await expect(
    members.getByText("3.00 EUR", { exact: false }).first()
  ).toBeVisible()
})

test("FastAPI serves the production PWA assets at their root scope", async ({
  request,
}) => {
  const origin = "http://127.0.0.1:8006"
  const index = await request.get(origin + "/")
  expect(index.ok()).toBe(true)
  expect(await index.text()).toContain('rel="manifest"')
  const manifest = await request.get(origin + "/manifest.webmanifest")
  expect(manifest.headers()["content-type"]).toContain(
    "application/manifest+json"
  )
  expect(await manifest.json()).toMatchObject({
    start_url: "/",
    scope: "/",
    display: "standalone",
  })
  const worker = await request.get(origin + "/sw.js")
  expect(worker.ok()).toBe(true)
  expect(worker.headers()["content-type"]).toContain("javascript")
  expect(worker.headers()["cache-control"]).toBe("no-cache")
  const icon = await request.get(origin + "/icons/icon-192.png")
  expect(icon.headers()["content-type"]).toBe("image/png")
  expect((await icon.body()).subarray(0, 8)).toEqual(
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10])
  )
  const offline = await request.get(origin + "/offline.html")
  expect(offline.ok()).toBe(true)
  expect(await offline.text()).toContain("You're offline")
})
