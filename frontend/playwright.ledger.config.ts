import { resolve } from "node:path"
import { defineConfig } from "@playwright/test"

// Explicit real-API suite. Both servers are owned fixtures; existing servers are rejected.
export default defineConfig({
  testDir: "./e2e",
  testMatch: "ledger.integration.ts",
  workers: 1,
  outputDir: "./test-results/integration",
  use: { baseURL: "http://127.0.0.1:5176" },
  webServer: [
    {
      command:
        "uv run --locked uvicorn tests.ledger_browser_server:create_app --factory --host 127.0.0.1 --port 8006",
      cwd: resolve(import.meta.dirname, ".."),
      url: "http://127.0.0.1:8006/health",
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5176 --strictPort",
      url: "http://127.0.0.1:5176",
      env: { API_PROXY_TARGET: "http://127.0.0.1:8006" },
      reuseExistingServer: false,
    },
  ],
})
