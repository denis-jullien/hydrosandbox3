import adapter from "@sveltejs/adapter-static";
import { sveltekit } from "@sveltejs/kit/vite";
import { defineConfig } from "vitest/config";

// SvelteKit 3 takes its options here: it refuses a svelte.config.js file.
export default defineConfig({
  plugins: [
    sveltekit({
      // One page; the server sends index.html for each path.
      adapter: adapter({ fallback: "index.html" }),
    }),
  ],
  // The WebGPU build of three.js is one chunk of about 840 kB; the page is served locally.
  build: { chunkSizeWarningLimit: 1000 },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
  server: { host: "127.0.0.1" },
  test: {
    include: ["src/**/*.test.ts"],
    environment: "happy-dom",
  },
});
