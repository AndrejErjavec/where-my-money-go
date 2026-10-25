import { resolve } from "node:path"
import { readFile } from "node:fs/promises"
import { expect, test } from "@playwright/test"

test("real upload persists through provider failure, explicit retry, renamed reimport and page reload", async ({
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
    page.getByRole("heading", { name: "Review possible duplicates" })
  ).toBeVisible()
  await page
    .getByRole("radio", {
      name: "Link CSV row 2 to existing transaction 1",
      exact: true,
    })
    .check()
  await page
    .getByRole("radio", {
      name: "Link CSV row 3 to existing transaction 1",
      exact: true,
    })
    .check()
  await page.getByRole("button", { name: "Import with these choices" }).click()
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
})
