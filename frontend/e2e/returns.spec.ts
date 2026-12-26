import { expect, test, type Page } from "@playwright/test"

const purchase = {
  id: "shoes",
  account_id: "default",
  account_number: "TEST-ACCOUNT",
  booking_date: null,
  transaction_date: "2026-04-10",
  direction: "expense",
  amount: "100.00",
  currency: "EUR",
  namen: "Synthetic shoes",
  counterparty: "Synthetic merchant",
  tag_stale: false,
  tag: null,
}
const source = {
  transaction_id: "refund",
  transaction_date: "2026-04-20",
  namen: "Synthetic refund",
  display_name: null,
  counterparty: "Synthetic merchant",
  amount: "30.00",
  available: "30.00",
}

async function mockReturns(page: Page) {
  const state = {
    returns: [] as { id: string; amount: string; linked: boolean }[],
    revision: 0,
    failNext: false,
    posts: [] as unknown[],
  }
  const returned = () =>
    state.returns.reduce((sum, item) => sum + Number(item.amount), 0)
  const entry = () => ({
    ...purchase,
    returned_amount: returned().toFixed(2),
    net_amount: (100 - returned()).toFixed(2),
    returns_revision: state.revision,
  })
  const view = () => ({
    transaction_id: purchase.id,
    amount: purchase.amount,
    returned_amount: returned().toFixed(2),
    remaining_amount: (100 - returned()).toFixed(2),
    returns_revision: state.revision,
    returns: state.returns.map((item) => ({
      id: item.id,
      amount: item.amount,
      source: item.linked ? { ...source, available: "0.00" } : null,
    })),
  })
  await page.route("**/api/**", (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    if (path === "/api/ledger/dashboard") {
      const full = returned() === 100
      const only = url.searchParams.get("returned_only") === "true"
      const entries = only === full ? [entry()] : []
      return route.fulfill({
        json: {
          transactions: {
            entries,
            total: entries.length,
            limit: 25,
            offset: 0,
          },
          income: "0.00",
          expenses: (100 - returned()).toFixed(2),
          currency: "EUR",
          categories: [],
          returned_count: full ? 1 : 0,
        },
      })
    }
    if (path.endsWith("/return-candidates")) {
      const used = state.returns.some((item) => item.linked)
      return route.fulfill({
        json: {
          entries: used ? [] : [source],
          total: used ? 0 : 1,
          limit: 5,
          offset: 0,
        },
      })
    }
    if (path === "/api/ledger/transactions/shoes/returns") {
      if (request.method() === "GET") return route.fulfill({ json: view() })
      const body = request.postDataJSON()
      state.posts.push(body)
      if (state.failNext) {
        state.failNext = false
        return route.fulfill({
          status: 409,
          json: { detail: "Returns changed; refresh before saving again." },
        })
      }
      state.revision++
      state.returns.push({
        id: `return-${state.revision}`,
        amount: Number(body.amount).toFixed(2),
        linked: body.return_transaction_id !== null,
      })
      return route.fulfill({ status: 201, json: view() })
    }
    return route.fulfill({
      status: 503,
      json: { detail: "Other synthetic panels unavailable" },
    })
  })
  return state
}

for (const viewport of [
  { name: "desktop", width: 1280, height: 900 },
  { name: "mobile", width: 390, height: 844 },
]) {
  test(`partial then full return on ${viewport.name}`, async ({ page }) => {
    await page.setViewportSize(viewport)
    const state = await mockReturns(page)
    await page.goto("/?page=dashboard")
    const list = page.getByRole("region", { name: "Matching transactions" })
    const separate = page.getByRole("region", { name: "Fully returned" })
    await expect(list.getByText("100.00 EUR")).toBeVisible()
    await expect(separate).toHaveCount(0)

    await list.getByRole("button", { name: "Actions for Synthetic" }).click()
    await page
      .getByRole("dialog", { name: "Edit transaction" })
      .getByRole("button", { name: "Returns" })
      .click()
    const dialog = page.getByRole("dialog", { name: "Returns" })
    await dialog.getByRole("radio", { name: /Synthetic refund/ }).check()
    const amount = dialog.getByLabel("Returned amount (EUR)")
    await expect(amount).toHaveValue("30.00")

    // A rejected save keeps the draft.
    state.failNext = true
    await dialog.getByRole("button", { name: "Add return" }).click()
    await expect(dialog.getByRole("alert")).toContainText("Returns changed")
    await expect(amount).toHaveValue("30.00")
    await dialog.getByRole("button", { name: "Add return" }).click()
    await expect(dialog.getByText("counts as 70.00 EUR")).toBeVisible()
    expect(state.posts.at(-1)).toEqual({
      amount: "30.00",
      return_transaction_id: "refund",
      expected_revision: 0,
    })

    await dialog.getByRole("radio", { name: "Type amount only" }).check()
    await dialog.getByRole("button", { name: "Everything (70.00)" }).click()
    await dialog.getByRole("button", { name: "Add return" }).click()
    await expect(dialog.getByText("counts as 0.00 EUR")).toBeVisible()
    expect(state.posts.at(-1)).toEqual({
      amount: "70.00",
      return_transaction_id: null,
      expected_revision: 1,
    })
    await dialog.getByRole("button", { name: "Close" }).click()

    await expect(separate.getByText("Fully returned: 100.00 EUR")).toBeVisible()
    await expect(
      list.getByText("No transactions match these filters.")
    ).toBeVisible()
    await expect(page.getByLabel("Total expenses", { exact: true })).toHaveText(
      "0.00 EUR"
    )
  })
}

test("an incoming transaction can be marked as a refund for a purchase", async ({
  page,
}) => {
  let linked = false
  let revision = 0
  let failNext = true
  const posts: unknown[] = []
  const target = () => ({
    transaction_id: purchase.id,
    transaction_date: purchase.transaction_date,
    namen: purchase.namen,
    display_name: null,
    counterparty: purchase.counterparty,
    amount: purchase.amount,
    remaining: linked ? "70.00" : "100.00",
    returns_revision: revision,
  })
  const income = () => ({
    ...purchase,
    id: "refund",
    namen: source.namen,
    direction: "income",
    amount: "30.00",
    transaction_date: source.transaction_date,
    returned_amount: linked ? "30.00" : "0.00",
    net_amount: linked ? "0.00" : "30.00",
    returns_revision: 0,
  })
  await page.route("**/api/**", (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === "/api/ledger/transactions")
      return route.fulfill({
        json: { entries: [income()], total: 1, limit: 25, offset: 0 },
      })
    if (path === "/api/ledger/transactions/refund/refunds")
      return route.fulfill({
        json: {
          transaction_id: "refund",
          amount: "30.00",
          used_amount: linked ? "30.00" : "0.00",
          available_amount: linked ? "0.00" : "30.00",
          refunds: linked
            ? [{ id: "link", amount: "30.00", purchase: target() }]
            : [],
        },
      })
    if (path === "/api/ledger/transactions/refund/refund-targets") {
      const entries = linked ? [] : [target()]
      return route.fulfill({
        json: { entries, total: entries.length, limit: 5, offset: 0 },
      })
    }
    if (path.startsWith("/api/ledger/transactions/shoes/returns")) {
      if (request.method() === "DELETE") {
        linked = false
        revision++
      } else {
        posts.push(request.postDataJSON())
        // Someone else changed the purchase: the retry must use its new revision.
        if (failNext) {
          failNext = false
          revision++
          return route.fulfill({
            status: 409,
            json: { detail: "Returns changed; refresh before saving again." },
          })
        }
        linked = true
        revision++
      }
      return route.fulfill({
        json: {
          transaction_id: "shoes",
          amount: "100.00",
          returned_amount: linked ? "30.00" : "0.00",
          remaining_amount: linked ? "70.00" : "100.00",
          returns_revision: revision,
          returns: [],
        },
      })
    }
    return route.fulfill({
      status: 503,
      json: { detail: "Other synthetic panels unavailable" },
    })
  })
  await page.goto("/?page=history")
  await page
    .getByRole("button", { name: "Actions for Synthetic refund" })
    .click()
  await page
    .getByRole("dialog", { name: "Edit transaction" })
    .getByRole("button", { name: "Refund for…" })
    .click()
  const dialog = page.getByRole("dialog", { name: "Refund for a purchase" })
  await dialog.getByRole("radio", { name: /Synthetic shoes/ }).check()
  const amount = dialog.getByLabel("Refunded amount (EUR)")
  await expect(amount).toHaveValue("30.00")

  await dialog.getByRole("button", { name: "Add refund" }).click()
  await expect(dialog.getByRole("alert")).toContainText("Returns changed")
  await expect(amount).toHaveValue("30.00")
  // The list reloads after a failure, which carries the current revision.
  await expect(dialog.getByRole("button", { name: "Add refund" })).toBeEnabled()
  await page.waitForTimeout(500)
  await dialog.getByRole("button", { name: "Add refund" }).click()
  await expect(dialog.getByText("counts as income 0.00 EUR")).toBeVisible()
  expect(posts.at(-1)).toEqual({
    amount: "30.00",
    return_transaction_id: "refund",
    expected_revision: 1,
  })
  await expect(page.getByText("Used as a return: 30.00 EUR")).toBeVisible()

  await dialog
    .getByRole("button", { name: "Remove refund of 30.00 EUR" })
    .click()
  await expect(dialog.getByText("counts as income 30.00 EUR")).toBeVisible()
})
