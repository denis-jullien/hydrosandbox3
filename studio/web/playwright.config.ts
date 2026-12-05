import { defineConfig } from "@playwright/test";

// The replay tests: the built page under `vite preview`, with no studio server (a test that
// needs the server routes the websocket and replays a record). The Chrome of the machine
// (channel "chrome"): no browser download. The tests on a real server have their own config
// (playwright.server.config.ts). Two workers run two files side by side; the tests of one
// file stay in one worker, in their order. The files share only the page server and files
// that they read.
export default defineConfig({
  testDir: "e2e",
  testIgnore: ["skeleton.spec.ts", "webgpu.server.spec.ts"],
  outputDir: "test-results/output",
  workers: 2,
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
