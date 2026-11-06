// Cache only this public, data-free reconnect page. Bump the version when it changes.
const CACHE_PREFIX = "transaction-categorizer-offline-"
const CACHE_NAME = `${CACHE_PREFIX}v1`
const OFFLINE_PAGE = "/offline.html"

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) =>
        cache.add(new Request(OFFLINE_PAGE, { cache: "reload" }))
      )
  )
  // Do not skipWaiting: updates must not interrupt open windows or unsaved drafts.
})

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys()
      await Promise.all(
        keys
          .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
      await self.clients.claim()
    })()
  )
})

self.addEventListener("fetch", (event) => {
  const request = event.request
  const url = new URL(request.url)
  // API reads/writes, uploads, assets and external URLs always use the network.
  if (
    request.method !== "GET" ||
    request.mode !== "navigate" ||
    url.origin !== self.location.origin ||
    url.pathname !== "/"
  )
    return
  event.respondWith(
    fetch(request).catch(async () => {
      const cache = await caches.open(CACHE_NAME)
      return (await cache.match(OFFLINE_PAGE)) ?? Response.error()
    })
  )
})
