// The rules of the server tier, checked one time at the end of each run (the global setup of
// playwright.server.config.ts gives the teardown):
// - the servers of the tests use their own run folder: the run folder of the user
//   ($XDG_RUNTIME_DIR/hydrosandbox) does not exist at the end when it did not exist at the
//   start (a studio of the user can hold it during the run: then this rule is not checked);
// - the tests write only in their copies: `git status` of the folder of the small craft of
//   the repository is at the end what it was at the start (a change of the person before the
//   run stays out of the check).
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..");
const ROOT = join(WEB, "..", "..");
const SMALL = "studio/server/tests/data/small";

/** The run folder of the user, or null when the machine has no XDG_RUNTIME_DIR. */
const userRun = (): string | null =>
  process.env.XDG_RUNTIME_DIR
    ? join(process.env.XDG_RUNTIME_DIR, "hydrosandbox")
    : null;

const changesOfSmall = (): string =>
  execFileSync("git", ["status", "--porcelain", "--", SMALL], {
    cwd: ROOT,
    encoding: "utf-8",
  });

export default function globalSetup(): () => void {
  const run = userRun();
  const runAtStart = run !== null && existsSync(run);
  if (runAtStart)
    console.log(
      `server_rules: ${run} exists at the start (a studio of the user); its check is not done`,
    );
  const smallAtStart = changesOfSmall();
  return () => {
    if (run !== null && !runAtStart && existsSync(run))
      throw new Error(
        `the run folder of the user ${run} exists after the server tier: a server of the ` +
          "tests did not use its own run folder",
      );
    const changes = changesOfSmall();
    if (changes !== smallAtStart)
      throw new Error(
        `the server tier changed the folder ${SMALL} of the repository: git status at the ` +
          `start:\n${smallAtStart}\nat the end:\n${changes}`,
      );
  };
}
