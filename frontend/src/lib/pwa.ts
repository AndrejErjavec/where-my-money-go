/** Register the public reconnect page without caching ledger data or reloading drafts. */
export async function registerPwa(): Promise<void> {
  if (!window.isSecureContext || !("serviceWorker" in navigator)) return
  try {
    await navigator.serviceWorker.register("/sw.js", {
      scope: "/",
      updateViaCache: "none",
    })
  } catch {
    // Installation is progressive enhancement; normal online use remains available.
    console.warn(
      "Offline support could not be enabled. The online app remains available."
    )
  }
}
