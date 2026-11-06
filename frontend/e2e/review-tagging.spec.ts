import { expect, test } from "@playwright/test"
import { selectOption } from "./select"

for (const width of [1280, 390]) {
  test(`review retries untagged transactions and retains drafts at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 })
    let attempts = 0
    const entry = {
      id: "shop",
      namen: "Synthetic shop",
      counterparty: null,
      direction: "expense",
      count: 2,
      category: "Unknown",
      reviewed: false,
      needs_review: true,
      accepted_from_ai: false,
      transfer: false,
      revision: "r1",
      untagged_count: 2,
    }
    await page.route("**/api/ledger/**", (route) =>
      route.fulfill({ status: 503, json: { detail: "Unavailable in fixture" } })
    )
    await page.route("**/api/ledger/review/groups*", (route) =>
      route.fulfill({
        json: {
          entries: [entry],
          total: 1,
          limit: 50,
          offset: 0,
          accounts: [],
          taxonomy_version: "v1",
          categories: ["Unknown", "Groceries"],
        },
      })
    )
    await page.route("**/api/ledger/review/classify", async (route) => {
      expect(route.request().postDataJSON()).toEqual({
        taxonomy_version: "v1",
        group_ids: ["shop"],
        max_batches: 4,
      })
      attempts++
      const failed = attempts === 1
      if (!failed) entry.untagged_count = 0
      await route.fulfill({
        json: {
          selected_count: 2,
          pending_count: failed ? 2 : 0,
          classification: {
            status: failed ? "failed" : "completed",
            api_calls: 1,
            input_tokens: 10,
            output_tokens: 5,
            descriptions_sent: 1,
            estimated_cost_usd: null,
            error: failed ? "Provider unavailable" : null,
            provider_responses: [
              {
                status: failed ? "error" : "success",
                model: "synthetic-model",
                response_id: failed ? null : "resp_test",
                request_id: "req_test",
                http_status: failed ? 429 : null,
                error_type: failed ? "RateLimitError" : null,
                error: failed ? "Provider unavailable" : null,
                items: failed
                  ? []
                  : [
                      {
                        id: "0",
                        namen: "Synthetic shop",
                        category: "Groceries",
                      },
                    ],
              },
            ],
          },
        },
      })
    })
    await page.goto("/")
    if (width === 390)
      await page.getByRole("button", { name: "Toggle Sidebar" }).click()
    await page.getByRole("button", { name: "Review", exact: true }).click()
    const tag = page.getByRole("combobox", {
      name: "Tag for Synthetic shop",
      exact: true,
    })
    await selectOption(tag, "Groceries")
    const action = page.getByRole("button", {
      name: "Try AI tagging (2 untagged)",
      exact: true,
    })
    await action.click()
    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: "Tagging error: Provider unavailable" })
    ).toBeVisible()
    await expect(tag).toHaveText("Groceries▼")
    await page
      .getByText("OpenAI response and tagging details · attempt 1", {
        exact: true,
      })
      .click()
    await expect(
      page
        .getByLabel("Tagging activity")
        .getByText('"http_status": 429', { exact: false })
    ).toBeVisible()
    await action.click()
    await expect(
      page.getByText(
        "Tagging succeeded: 1 API calls; 0 still untagged in these groups.",
        { exact: true }
      )
    ).toBeVisible()
    await expect(tag).toHaveText("Groceries▼")
    await expect(
      page.getByRole("button", {
        name: "Try AI tagging (0 untagged)",
        exact: true,
      })
    ).toBeDisabled()
    await page
      .getByText("OpenAI response and tagging details · attempt 2", {
        exact: true,
      })
      .click()
    await expect(
      page
        .getByLabel("Tagging activity")
        .getByText('"response_id": "resp_test"', { exact: false })
    ).toBeVisible()
    expect(attempts).toBe(2)
    await page.screenshot({
      path: test.info().outputPath(`review-tagging-${width}.png`),
      fullPage: true,
    })
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth
      )
    ).toBe(true)
  })
}
