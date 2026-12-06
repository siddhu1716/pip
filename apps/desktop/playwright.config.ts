import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: "http://127.0.0.1:4173",
    channel: process.env.PIP_TEST_BROWSER_CHANNEL,
    viewport: { width: 1040, height: 760 },
    locale: "en-US",
    timezoneId: "UTC",
  },
  webServer: {
    command: "npm run build && npm run preview",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: false,
  },
});
