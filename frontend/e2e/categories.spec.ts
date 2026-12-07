import { expect, test, type Page } from "@playwright/test"

const categories = [
  ["a", "Groceries", "#22a06b", 4],
  ["h", "Housing", "#5b3df5", 2],
  ["r", "Restaurants", "#ff6b4a", 9],
  ["t", "Technology", "#d3af45", 3],
  ["u", "Unknown", "#6b6584", 1],
].map(([id, name, color, transaction_count]) => ({
  id,
  name,
  description: `Synthetic ${name}`,
  examples: [],
  color,
  transaction_count,
}))

async function mockApi(page: Page) {
  const puts: unknown[] = []
  const retags: unknown[] = []
  let revision = 1
  await page.route("**/api/ledger/**", async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const method = route.request().method()
    if (path === "/api/ledger/taxonomy" && method === "GET")
      return route.fulfill({
        json: {
          taxonomy_id: "t",
          version_id: `v${revision}`,
          revision,
          categories,
        },
      })
    if (path === "/api/ledger/taxonomy" && method === "PUT") {
      puts.push(route.request().postDataJSON())
      if (puts.length === 1)
        return route.fulfill({
          status: 409,
          json: { detail: "Taxonomy changed; refresh before saving." },
        })
      revision = 2
      return route.fulfill({
        json: {
          taxonomy: {
            taxonomy_id: "t",
            version_id: "v2",
            revision,
            categories: [
              { ...categories[0], name: "Food at home" },
              categories[2],
              categories[3],
              {
                id: "n",
                name: "Travel",
                description: "Trips",
                examples: [],
                color: "#e64b9a",
                transaction_count: 0,
              },
              categories[4],
            ],
          },
          changed: true,
          added: ["n"],
          removed: [{ id: "h", name: "Housing", transaction_count: 2 }],
          cleared_decisions: 1,
        },
      })
    }
    if (path === "/api/ledger/taxonomy/retag-preview")
      return route.fulfill({
        json: {
          scope: url.searchParams.get("scope"),
          transactions: 7,
          descriptions: 3,
          estimated_api_calls: 1,
        },
      })
    if (path === "/api/ledger/taxonomy/retag") {
      retags.push(route.request().postDataJSON())
      return route.fulfill({
        json: {
          selected_count: 7,
          pending_count: 0,
          classification: {
            status: "completed",
            api_calls: 1,
            input_tokens: 10,
            output_tokens: 5,
            descriptions_sent: 3,
            estimated_cost_usd: null,
            error: null,
            provider_responses: [],
          },
        },
      })
    }
    return route.fulfill({ status: 503, json: { detail: "Unavailable" } })
  })
  return { puts, retags }
}

for (const width of [1280, 390]) {
  test(`categories list and editor rename, add, delete and re-tag at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 })
    const { puts, retags } = await mockApi(page)
    await page.goto("/?page=categories")
    const list = page.getByRole("list", { name: "Categories" })
    const row = (name: string) =>
      list.getByRole("button", { name: new RegExp(`^${name}`) })
    const name = page.getByLabel("Name", { exact: true })
    // On narrow screens the list and the editor take turns.
    const showList = async () => {
      const back = page.getByRole("button", { name: "All categories" })
      if (await back.isVisible()) await back.click()
    }
    const open = async (label: string) => {
      await showList()
      await row(label).click()
    }
    await expect(list.getByRole("listitem")).toHaveCount(5)
    await expect(page.getByText("5 categories")).toBeVisible()
    if (width < 768) await expect(name).toBeHidden()
    else await expect(name).toHaveValue("Groceries")

    // Search narrows the list and keeps the full set of drafts.
    await page.getByLabel("Search categories").fill("ho")
    await expect(list.getByRole("listitem")).toHaveCount(1)
    await expect(page.getByText("1 of 5 categories")).toBeVisible()
    await page.getByLabel("Search categories").fill("zzz")
    await expect(page.getByText(/No category matches/)).toBeVisible()
    await page.getByLabel("Search categories").fill("")

    // A rename survives switching to another category and back.
    await open("Groceries")
    await name.fill("Food at home")
    await open("Restaurants")
    await expect(name).toHaveValue("Restaurants")
    await open("Food at home")
    await expect(name).toHaveValue("Food at home")
    await showList()
    await expect(row("Food at home")).toContainText("edited")

    // The Unknown category is required and locked.
    await open("Unknown")
    await expect(name).toBeDisabled()
    await expect(
      page.getByRole("button", { name: /^Delete Unknown/ })
    ).toHaveCount(0)

    // A blank new category is ignored; a named one needs a description.
    await showList()
    await page.getByRole("button", { name: "Add category" }).click()
    await expect(page.getByText("1 unsaved change")).toBeVisible()
    await name.fill("Travel")
    await expect(page.getByRole("alert")).toContainText("Describe what belongs")
    const save = page.getByRole("button", { name: "Save categories" })
    await expect(save).toBeDisabled()
    await page.getByLabel("Description", { exact: true }).fill("Trips")
    await expect(save).toBeEnabled()
    await expect(page.getByText("2 unsaved changes")).toBeVisible()

    // Deleting needs an explicit confirmation.
    await open("Housing")
    await page.getByRole("button", { name: "Delete Housing" }).click()
    await expect(
      page.getByText(/2 transactions become Unknown/).first()
    ).toBeVisible()
    await showList()
    await expect(row("Housing")).toContainText("deleting")
    await expect(save).toBeDisabled()
    await page
      .getByLabel(/Delete Housing: 2 transactions become Unknown/)
      .check()
    await expect(save).toBeEnabled()

    // A conflict keeps every draft; the retry saves exactly what was typed.
    await save.click()
    await expect(page.getByRole("alert")).toContainText("refresh before saving")
    await showList()
    await expect(row("Food at home")).toBeVisible()
    await save.click()
    await expect(page.getByRole("status").first()).toContainText(
      "1 added. 1 deleted; 2 transactions became Unknown."
    )
    expect(puts[1]).toEqual({
      expected_revision: 1,
      categories: [
        {
          id: "a",
          name: "Food at home",
          description: "Synthetic Groceries",
          examples: [],
          color: "#22a06b",
        },
        {
          id: "r",
          name: "Restaurants",
          description: "Synthetic Restaurants",
          examples: [],
          color: "#ff6b4a",
        },
        {
          id: "t",
          name: "Technology",
          description: "Synthetic Technology",
          examples: [],
          color: "#d3af45",
        },
        {
          id: "u",
          name: "Unknown",
          description: "Synthetic Unknown",
          examples: [],
          color: "#6b6584",
        },
        {
          id: null,
          name: "Travel",
          description: "Trips",
          examples: [],
          color: null,
        },
      ],
    })
    await expect(
      page.getByLabel("All transactions", { exact: false })
    ).toBeChecked()
    await expect(
      page.getByText(/7 transactions · 3 distinct descriptions/)
    ).toBeVisible()
    await page.getByRole("button", { name: "Re-tag with AI" }).click()
    await expect(
      page.getByText(/Asked about 3 descriptions. 0 transactions still/)
    ).toBeVisible()
    expect(retags).toEqual([
      { taxonomy_version: "v2", scope: "all", max_batches: 4 },
    ])
    await page.getByRole("button", { name: "Done" }).click()
    await expect(
      page
        .getByRole("region", { name: "Save changes" })
        .getByText("No unsaved changes")
    ).toBeVisible()
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth
      )
    ).toBe(true)
  })
}

test("slash focuses search and arrow keys move through the list", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await mockApi(page)
  await page.goto("/?page=categories")
  const list = page.getByRole("list", { name: "Categories" })
  await expect(list.getByRole("listitem")).toHaveCount(5)
  await page.keyboard.press("/")
  await expect(page.getByLabel("Search categories")).toBeFocused()
  await page.getByLabel("Search categories").fill("")
  await list.getByRole("button", { name: /^Groceries/ }).focus()
  await page.keyboard.press("ArrowDown")
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Housing")
  await page.keyboard.press("ArrowDown")
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue(
    "Restaurants"
  )
})
