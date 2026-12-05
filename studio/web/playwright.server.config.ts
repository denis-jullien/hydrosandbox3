import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

// The end-to-end tests on a real studio server (npm run build first). The Chrome of the machine
// (channel "chrome"), in two projects:
// - "server" (e2e/skeleton.spec.ts): the server of the guide catamaran below serves the built
//   page and the websocket. It runs from the root of the repository; its kept results go to
//   test-results/, not to the build/ folder of the guide.
// - "webgpu" (e2e/webgpu.server.spec.ts): the view on WebGPU. Its test starts its own server.
//   Chrome gets the GPU flags of scripts/pictures.mjs and the two flags of WebGPU: with the GPU
//   flags only, a headless Chrome gives no WebGPU adapter.
export const PORT = 8791;
/** The run folder of the server (the variable HYDROSANDBOX_STUDIO_RUN), as an absolute path. */
const RUN_FOLDER = join(
  dirname(fileURLToPath(import.meta.url)),
  "test-results",
  "server-run",
);

/** The flags of Chrome for the GPU in a headless run (HARDWARE_FLAGS of scripts/pictures.mjs). */
const GPU_FLAGS = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl"];
const WEBGPU_FLAGS = ["--enable-unsafe-webgpu", "--enable-features=Vulkan"];

export default defineConfig({
  testDir: "e2e",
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
      `pixi run -e studio python -m hydrosandbox_studio tests/craft/data/guide/cat.yaml ` +
      `--port ${PORT} --no-open --kept studio/web/test-results/server-kept`,
    cwd: "../..",
    // the entry of the server goes into a run folder of the tests, not into that of the user
    // (Playwright adds the variables of this process)
    env: { HYDROSANDBOX_STUDIO_RUN: RUN_FOLDER },
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
