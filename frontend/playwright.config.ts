import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  timeout: 120_000,
  workers: 1,
  reporter: "list",
  use: { baseURL: process.env.CLAIMLENS_TEST_BASE_URL || "http://127.0.0.1:3100", channel: process.env.CI ? undefined : "msedge", viewport: { width: 1280, height: 900 }, trace: "retain-on-failure" },
});
