import { defineConfig } from "@playwright/test";

// The end-to-end tests on a real studio server (npm run build first). The Chrome of the machine
// (channel "chrome"), in two projects:
// - "server" (e2e/skeleton.spec.ts): the server of a copy of the small craft (e2e/serve_copy.mjs:
//   the copy is in test-results/server-copy/small) serves the built page and the websocket. Its
//   store folder is test-results/server-kept, empty at the start; its run folder is
//   test-results/server-run, not the run folder of the user.
// - "webgpu" (e2e/webgpu.server.spec.ts): the view on WebGPU. Its test starts its own server on
//   another copy. Chrome gets the GPU flags of scripts/pictures.mjs and the two flags of WebGPU:
//   with the GPU flags only, a headless Chrome gives no WebGPU adapter.
export const PORT = 8791;

/** The flags of Chrome for the GPU in a headless run (HARDWARE_FLAGS of scripts/pictures.mjs). */
const GPU_FLAGS = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl"];
const WEBGPU_FLAGS = ["--enable-unsafe-webgpu", "--enable-features=Vulkan"];

export default defineConfig({
  testDir: "e2e",
  // at the end of each run: no run folder of the user, no change of the small craft of the
  // repository (e2e/server_rules.ts)
  globalSetup: "./e2e/server_rules.ts",
  projects: [
    { name: "server", testMatch: "skeleton.spec.ts" },
    {
      name: "webgpu",
      testMatch: "webgpu.server.spec.ts",
      use: { launchOptions: { args: [...GPU_FLAGS, ...WEBGPU_FLAGS] } },
    },
  ],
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
      `node e2e/serve_copy.mjs ../server/tests/data/small ${PORT} ` +
      `--kept test-results/server-kept`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    timeout: 60_000,
    // SIGTERM: the server ends its worker and removes its entry from the run folder
    gracefulShutdown: { signal: "SIGTERM", timeout: 15_000 },
  },
});
