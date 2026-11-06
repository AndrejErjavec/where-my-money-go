import { defineConfig } from "@playwright/test"

export default defineConfig({
  testDir: "./e2e",
  projects: [
    {
      name: "workflows",
      testIgnore: "pwa.spec.ts",
      use: { baseURL: "http://127.0.0.1:5175" },
    },
    {
      name: "pwa",
      testMatch: "pwa.spec.ts",
      use: { baseURL: "http://127.0.0.1:5177", serviceWorkers: "allow" },
    },
  ],
  webServer: [
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5175 --strictPort",
      url: "http://127.0.0.1:5175",
      reuseExistingServer: !process.env.CI,
    },
    {
      command:
        "npm run build && npm run preview -- --host 127.0.0.1 --port 5177 --strictPort",
      url: "http://127.0.0.1:5177",
      reuseExistingServer: false,
    },
  ],
})
