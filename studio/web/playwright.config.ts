import { defineConfig } from "@playwright/test";

// The Chrome of the machine (channel "chrome"): no browser download.
export default defineConfig({
  testDir: "e2e",
  outputDir: "test-results/output",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:4173",
    channel: "chrome",
    viewport: { width: 1280, height: 800 },
  },
  webServer: {
    command: "npx vite preview --host 127.0.0.1 --port 4173 --strictPort",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: false,
  },
});
