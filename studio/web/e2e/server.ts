// A studio server that a test of the server tier starts and stops itself (playwright.server
// .config.ts): a free port, the start of `hydrosandbox_studio` on a craft, and its end by its
// own pid.
import { spawn, type ChildProcess } from "node:child_process";
import { createServer } from "node:net";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

/** The root of the repository. */
export const ROOT = join(
  dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "..",
);
/** The Python of the environment `studio`: the test ends the server by its own pid. */
const PYTHON = join(ROOT, ".pixi", "envs", "studio", "bin", "python");
/** The run folder of the servers of the tests (the variable HYDROSANDBOX_STUDIO_RUN). */
const RUN_FOLDER = join(ROOT, "studio", "web", "test-results", "server-run");

/** A craft of the guide (`tests/craft/data/guide/<name>.yaml`). */
export const guideCraft = (name: string): string =>
  join(ROOT, "tests", "craft", "data", "guide", `${name}.yaml`);

/** A free port of 127.0.0.1. */
export function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address ? address.port : 0;
      probe.close(() => resolve(port));
    });
  });
}

/** Start a server of `craft` on `port` with its kept results in `kept`; resolve when it prints
 *  its address. */
export function startServer(
  craft: string,
  port: number,
  kept: string,
): Promise<ChildProcess> {
  const child = spawn(
    PYTHON,
    [
      "-m",
      "hydrosandbox_studio",
      craft,
      "--port",
      String(port),
      "--no-open",
    ].concat(["--kept", kept]),
    {
      cwd: ROOT,
      stdio: ["ignore", "pipe", "inherit"],
      // the entry of the server goes into a run folder of the tests, not into that of the user
      env: { ...process.env, HYDROSANDBOX_STUDIO_RUN: RUN_FOLDER },
    },
  );
  return new Promise((resolve, reject) => {
    const limit = setTimeout(() => {
      reject(new Error(`the server gave no address in 30 s (port ${port})`));
    }, 30_000);
    let out = "";
    child.stdout!.on("data", (data: Buffer) => {
      out += data.toString();
      if (out.includes(`hs studio: http://127.0.0.1:${port}`)) {
        clearTimeout(limit);
        resolve(child);
      }
    });
    child.once("exit", (code) => {
      clearTimeout(limit);
      reject(new Error(`the server ended with code ${code}: ${out}`));
    });
  });
}

/** Send SIGTERM to `child`; resolve when it ended (SIGKILL after 15 s). */
export function stopServer(child: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    if (child.exitCode !== null || child.signalCode !== null) return resolve();
    const limit = setTimeout(() => child.kill("SIGKILL"), 15_000);
    child.once("exit", () => {
      clearTimeout(limit);
      resolve();
    });
    child.kill("SIGTERM");
  });
}
