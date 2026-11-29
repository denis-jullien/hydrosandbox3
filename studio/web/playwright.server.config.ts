import { defineConfig } from "@playwright/test";

// The end-to-end test of the step on a real studio server (e2e/skeleton.spec.ts): the server of
// the guide catamaran serves the built page (npm run build first) and the websocket. It runs
// from the root of the repository; its kept results go to test-results/, not to the build/
// folder of the guide. The Chrome of the machine (channel "chrome").
export const PORT = 8791;

export default defineConfig({
  testDir: "e2e",
  testMatch: "skeleton.spec.ts",
  outputDir: "test-results/server-output",
  workers: 1,
  timeout: 90_000,
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: "chrome",
    viewport: { width: 1280, height: 800 },
    screenshot: "only-on-failure",
  },
  webServer: {
    command:
      `pixi run -e studio python -m hydrosandbox_studio tests/craft/data/guide/cat.yaml ` +
      `--port ${PORT} --no-open --kept studio/web/test-results/server-kept`,
    cwd: "../..",
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
