// Start a studio server on a copy of a craft folder, for the server tier
// (playwright.server.config.ts):
//   node e2e/serve_copy.mjs <craft folder> <port> [other options of the server]
// It copies the folder to test-results/server-copy/<name of the folder> (a copy made again at
// each start) and serves the craft file <name of the folder>.py of the copy, so a test can
// write the craft file and the server can write its params file: nothing is written beside a
// file of the repository. A folder of `--kept` is made again empty: the store has no kept
// result at the start. That folder must be under test-results/ of the page, so that a slip
// cannot remove a real store. The run folder of the server is test-results/server-run, not the run
// folder of the user. SIGTERM or SIGINT goes to the server; this process ends with it.
import { spawn } from "node:child_process";
import { cpSync, mkdirSync, rmSync } from "node:fs";
import { basename, dirname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

/** The folder of the page (studio/web). */
const WEB = join(dirname(fileURLToPath(import.meta.url)), "..");
/** The root of the repository. */
const ROOT = join(WEB, "..", "..");
/** The Python of the environment `studio`. */
const PYTHON = join(ROOT, ".pixi", "envs", "studio", "bin", "python");
/** The folder of the outputs of the tests. */
const RESULTS = join(WEB, "test-results");
/** The folder of the copies. */
export const COPIES = join(WEB, "test-results", "server-copy");
/** The run folder of the servers of the tests (the variable HYDROSANDBOX_STUDIO_RUN). */
export const RUN_FOLDER = join(WEB, "test-results", "server-run");

/**
 * Copy the craft folder `folder` to `COPIES/<into>` (default: the name of the folder; the old
 * copy goes first) and give the path of the craft file of the copy.
 * @param {string} folder
 * @param {string} [into]
 * @returns {string}
 */
export function copyOf(folder, into) {
  const name = basename(resolve(folder));
  const copy = join(COPIES, into ?? name);
  rmSync(copy, { recursive: true, force: true });
  cpSync(folder, copy, { recursive: true });
  return join(copy, `${name}.py`);
}

/** Copy the folder, then start the server on the copy and wait for its end. */
function main() {
  const [folder, port, ...rest] = process.argv.slice(2);
  if (folder === undefined || port === undefined) {
    console.error(
      "give: node e2e/serve_copy.mjs <craft folder> <port> [options]",
    );
    process.exit(2);
  }
  const craft = copyOf(resolve(folder));
  const kept = rest.indexOf("--kept");
  if (kept >= 0 && rest[kept + 1] !== undefined) {
    const store = resolve(rest[kept + 1]);
    if (!store.startsWith(RESULTS + sep)) {
      console.error(
        `serve_copy.mjs: the --kept folder ${store} is not under ${RESULTS}: ` +
          "it is made again empty, so give a folder under test-results/",
      );
      process.exit(2);
    }
    rmSync(store, { recursive: true, force: true });
    mkdirSync(store, { recursive: true });
    rest[kept + 1] = store;
  }
  const server = spawn(
    PYTHON,
    ["-m", "hydrosandbox_studio", craft, "--port", port, "--no-open", ...rest],
    {
      cwd: ROOT,
      stdio: "inherit",
      env: { ...process.env, HYDROSANDBOX_STUDIO_RUN: RUN_FOLDER },
    },
  );
  for (const signal of /** @type {const} */ (["SIGTERM", "SIGINT"]))
    process.on(signal, () => server.kill(signal));
  server.on("error", (error) => {
    console.error(
      `serve_copy.mjs: the server did not start (${PYTHON}): ${error.message}. ` +
        "Make the environment first: pixi install -e studio",
    );
    process.exit(1);
  });
  server.on("exit", (code, signal) => process.exit(code ?? (signal ? 1 : 0)));
}

if (
  process.argv[1] &&
  resolve(process.argv[1]) === fileURLToPath(import.meta.url)
)
  main();
