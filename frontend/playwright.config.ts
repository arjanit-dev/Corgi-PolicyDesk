import { defineConfig, devices } from "@playwright/test";

/**
 * E2E tests run against a running stack (frontend on 3100, backend on 8100 with
 * ENABLE_DEMO_RESET=true and the simulated payment provider enabled).
 * Each spec resets the demo data first, so specs run serially.
 */
export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
