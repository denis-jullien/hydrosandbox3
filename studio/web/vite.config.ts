import adapter from "@sveltejs/adapter-static";
import { sveltekit } from "@sveltejs/kit/vite";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";

// SvelteKit 3 takes its options here: it refuses a svelte.config.js file.
export default defineConfig({
  plugins: [
    // Tailwind makes the classes of the kit (src/lib/kit); its entry is src/lib/theme.css.
    tailwindcss(),
    sveltekit({
      // One page; the server sends index.html for each path.
      adapter: adapter({ fallback: "index.html" }),
    }),
  ],
  // The WebGPU build of three.js is one chunk of about 840 kB; the page is served locally.
  build: { chunkSizeWarningLimit: 1000 },
  // The page server of the replay tier (playwright.config.ts) reaches no studio server: with no
  // own proxy, `vite preview` takes the proxy of `server`, and a test could reach a studio
  // server on port 8790 that the tier did not start. An empty proxy is not enough: its
  // upgrade listener never answers, and the websocket of the page hangs for 5 s. This rule
  // ends the /ws upgrade at once with 404 (bypass gives false) and contacts no port.
  preview: {
    host: "127.0.0.1",
    port: 4173,
    strictPort: true,
    proxy: {
      "/ws": { target: "ws://127.0.0.1:9", ws: true, bypass: () => false },
    },
  },
  server: {
    host: "127.0.0.1",
    // The dev server sends the websocket of the page to a studio server on port 8790 (not 8765:
    // on the machine of the project, the corpus server holds 8765):
    //   pixi run -e studio hs studio <craft.py> --port 8790 --no-open
    // The studio server accepts only the origin of its own host and port. For the page of the
    // dev server (port 5173), start it with this variable:
    //   HYDROSANDBOX_STUDIO_ORIGINS=http://127.0.0.1:5173,http://localhost:5173
    proxy: { "/ws": { target: "ws://127.0.0.1:8790", ws: true } },
  },
  // The unit tests take the browser build of svelte (its effects run, as in the page); the
  // build of the page is not changed.
  resolve: process.env.VITEST ? { conditions: ["browser"] } : undefined,
  test: {
    include: ["src/**/*.test.ts"],
    environment: "happy-dom",
  },
});
