import { defineConfig } from "@playwright/test";

// E2E membutuhkan backend + PostgreSQL + Redis yang sedang berjalan.
// Frontend dijalankan otomatis lewat `vite` (webServer di bawah).
// Di Windows jalankan sekali: npx playwright install chromium
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    launchOptions: process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {},
  },
  webServer: {
    command: "npm run dev",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
