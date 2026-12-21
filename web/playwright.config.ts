import { defineConfig, devices } from "@playwright/test";
const live = process.env.LIVE; // for example https://weather.sharlay.com, to test the published site
export default defineConfig({
  testDir: "tests",
  webServer: live ? undefined : { command: "node serve.mjs", url: "http://localhost:4173", reuseExistingServer: true },
  use: { baseURL: live ?? "http://localhost:4173" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
    // The explorer leans on newer browser features than the other pages do
    { name: "firefox", testMatch: "explore.spec.ts", use: { ...devices["Desktop Firefox"] } },
    { name: "safari", testMatch: "explore.spec.ts", use: { ...devices["Desktop Safari"] } },
  ],
});
