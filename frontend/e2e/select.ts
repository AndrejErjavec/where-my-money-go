import { expect, type Locator } from "@playwright/test"

export function selectLabel(value: string): string {
  const labels: Record<string, string> = {
    income: "Income",
    expense: "Expense",
    yes: "Yes — exclude from income/expenses",
    no: "No",
    light: "Light",
    dark: "Dark",
    system: "System",
    date_desc: "Date: newest first",
    date_asc: "Date: oldest first",
    amount_desc: "Amount: highest first",
    amount_asc: "Amount: lowest first",
    all: "All time",
    this_month: "This month",
    last_month: "Last month",
    "7d": "Last 7 days",
    "30d": "Last 30 days",
    "365d": "Last year",
    custom: "Custom…",
  }
  return labels[value] ?? value
}

export async function selectOption(control: Locator, value: string) {
  await control.click()
  await expect(control).toHaveAttribute("aria-controls", /.+/)
  const popupId = await control.getAttribute("aria-controls")
  expect(popupId).toBeTruthy()
  await control
    .page()
    .locator(`[id="${popupId}"]`)
    .getByRole("option", { name: selectLabel(value), exact: true })
    .click()
}
