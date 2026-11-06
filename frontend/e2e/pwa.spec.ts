import { expect, test } from "@playwright/test"

// The PWA project uses its own production preview. Every API call is synthetic.
test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Synthetic offline fixture" },
    })
  )
})

test("production app exposes install metadata, icons and an active worker", async ({
  page,
}) => {
  await page.goto("/")
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute(
    "href",
    "/manifest.webmanifest"
  )
  const response = await page.request.get("/manifest.webmanifest")
  expect(response.ok()).toBe(true)
  const manifest = await response.json()
  expect(manifest).toMatchObject({
    id: "/",
    name: "Transaction Categorizer",
    start_url: "/",
    scope: "/",
    display: "standalone",
  })
  expect(manifest.icons).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      }),
      expect.objectContaining({
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      }),
      expect.objectContaining({
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      }),
    ])
  )
  for (const [src, size] of [
    ["/icons/icon-192.png", 192],
    ["/icons/icon-512.png", 512],
    ["/icons/maskable-512.png", 512],
    ["/icons/apple-touch-icon.png", 180],
  ] as const) {
    const dimensions = await page.evaluate(async (src) => {
      const image = new Image()
      image.src = src
      await image.decode()
      return [image.naturalWidth, image.naturalHeight]
    }, src)
    expect(dimensions).toEqual([size, size])
  }
  const devtools = await page.context().newCDPSession(page)
  const parsed = await devtools.send("Page.getAppManifest")
  expect(parsed.errors).toEqual([])
  const installability = await devtools.send("Page.getInstallabilityErrors")
  expect(installability.installabilityErrors).toEqual([])
  await devtools.detach()
  await page.evaluate(() => navigator.serviceWorker.ready)
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
  expect(
    await page.evaluate(
      async () => (await navigator.serviceWorker.getRegistration())?.scope
    )
  ).toBe(new URL("/", page.url()).href)
})

test("offline fallback caches no API data, preserves unrelated caches and reconnects", async ({
  page,
  context,
}) => {
  await page.goto("/offline.html")
  await page.evaluate(async () => {
    await caches.open("transaction-categorizer-offline-obsolete")
    await caches.open("unrelated-app-cache")
  })
  await page.goto("/?page=history")
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
  await expect
    .poll(() =>
      page.evaluate(async () =>
        (await caches.keys()).includes(
          "transaction-categorizer-offline-obsolete"
        )
      )
    )
    .toBe(false)
  expect(await page.evaluate(() => caches.keys())).toContain(
    "unrelated-app-cache"
  )
  const urls = await page.evaluate(async () => {
    const owned = (await caches.keys()).filter((key) =>
      key.startsWith("transaction-categorizer-offline-")
    )
    return (
      await Promise.all(
        owned.map(async (key) =>
          (await (await caches.open(key)).keys()).map(
            (request) => new URL(request.url).pathname
          )
        )
      )
    ).flat()
  })
  expect(urls).toEqual(["/offline.html"])
  await page.unroute("**/api/**")
  await context.setOffline(true)
  await page.reload()
  await expect(
    page.getByRole("heading", { name: "You're offline", exact: true })
  ).toBeVisible()
  expect(
    await page.evaluate(async () => {
      try {
        await fetch("/api/ledger/transactions")
        return false
      } catch {
        return true
      }
    })
  ).toBe(true)
  await page.screenshot({
    path: test.info().outputPath("pwa-offline-desktop.png"),
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({
    path: test.info().outputPath("pwa-offline-mobile.png"),
    fullPage: true,
  })
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth
    )
  ).toBe(true)
  await context.setOffline(false)
  await page.route("**/api/**", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Synthetic offline fixture" },
    })
  )
  await page.getByRole("link", { name: "Try again" }).click()
  await expect(
    page.getByRole("heading", { name: "Import", exact: true, level: 1 })
  ).toBeVisible()
})

test("service-worker updates wait without replacing the open app or its filters", async ({
  page,
}) => {
  await page.goto("/?page=history")
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
  const search = page
    .locator("#view-history")
    .getByRole("searchbox", { name: "Search transactions", exact: true })
  await search.fill("Unsaved filter")
  const before = await page.evaluate(
    () => navigator.serviceWorker.controller?.scriptURL
  )
  await page.evaluate(() =>
    navigator.serviceWorker.register("/sw.js?update-test=1", {
      scope: "/",
      updateViaCache: "none",
    })
  )
  await page.waitForFunction(
    async () =>
      (await navigator.serviceWorker.getRegistration())?.waiting?.state ===
      "installed"
  )
  expect(
    await page.evaluate(() => navigator.serviceWorker.controller?.scriptURL)
  ).toBe(before)
  await expect(search).toHaveValue("Unsaved filter")
  await expect(
    page.getByRole("heading", { name: "History", exact: true, level: 1 })
  ).toBeVisible()
})

test("development sessions do not install a persistent worker", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:5175/")
  await expect(
    page.getByRole("heading", { name: "Import", exact: true, level: 1 })
  ).toBeVisible()
  expect(
    await page.evaluate(() => navigator.serviceWorker.getRegistrations())
  ).toEqual([])
})
