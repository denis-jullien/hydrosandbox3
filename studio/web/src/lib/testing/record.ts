// The records of the real studio server (scripts/record_studio_session.py), for the unit tests
// in node: each message with the binary frames that come after it. `small`: the small craft of
// the tests of the server (studio/server/tests/data/small/small.py); its story is the open, a
// save with the body mass 13, a save with the axis of the joint `rake` as two numbers (the
// load fails), the first text again, a save with the twist 1 deg (a new loft of the wing,
// then its new lattice: the live order of a picture), and a change of the body mass to 14 by the
// parameters card (`set_param`: the server makes the params file with the set `default` in use).
// `minipoc`: vessels/minipoc/minipoc.py;
// its story is the open, with its two reference reads stopped while they wait. The open is a
// page that opens late after picture 1 is complete: it gets the held messages in their order.
// `live_minipoc` (scripts/record_live_stream.py): the live messages that one page gets while a
// real tap reads the MiniPOC loop; play it after `minipoc`. Its steps are `LIVE_MINIPOC_STEPS`
// (README.md of its folder): `recordedStep("live_minipoc", liveStep("paused"))`.
// Its `run_file` is a path of the machine of the recording: no test may depend on it. Its
// `t_s` and `since_s` are 0, and it is a fast page (each message, no `dropped`): a test of an
// elapsed time or of "latest wins" needs a fixture of its own.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ServerMessage } from "#lib/link/protocol.ts";

const FOLDER = dirname(fileURLToPath(import.meta.url));

export type RecordName = "small" | "minipoc" | "live_minipoc";

/** The names of the steps of the record `live_minipoc`, in their order (`STEP_NAMES` of
 *  scripts/record_live_stream.py; the test of the records of the server checks that they are
 *  the same). */
export const LIVE_MINIPOC_STEPS = [
  "no plant",
  "waiting",
  "running",
  "paused",
  "step 4",
  "resumed",
  "running again",
  "reset",
  "waiting in epoch 1",
  "running in epoch 1",
  "stale",
  "no tap",
] as const;

export type LiveStep = (typeof LIVE_MINIPOC_STEPS)[number];

/** The number (from 1) of the step `name` of the record `live_minipoc`. */
export function liveStep(name: LiveStep): number {
  return LIVE_MINIPOC_STEPS.indexOf(name) + 1;
}

export type Recorded = { message: ServerMessage; frames: ArrayBuffer[] };

/** The steps of each record, read one time. */
const read = new Map<RecordName, Recorded[][]>();

function steps(name: RecordName): Recorded[][] {
  const known = read.get(name);
  if (known !== undefined) return known;
  const folder = join(FOLDER, name);
  const documents = JSON.parse(
    readFileSync(join(folder, "session.json"), "utf-8"),
  ) as ServerMessage[][];
  let next = 0;
  const made = documents.map((step) =>
    step.map((message) => {
      const count = "arrays" in message ? message.arrays.length : 0;
      const frames: ArrayBuffer[] = [];
      for (let i = 0; i < count; i += 1, next += 1) {
        const frame = `frame-${String(next).padStart(3, "0")}.bin`;
        const bytes = readFileSync(join(folder, frame));
        // a copy that starts at byte 0, as a websocket gives it
        frames.push(new Uint8Array(bytes).slice().buffer);
      }
      return { message, frames };
    }),
  );
  read.set(name, made);
  return made;
}

/** The messages of the first `upTo` steps of the story of the record `name` (each step with
 *  no `upTo`), in their order, each with its frames (one for each array). Each call gives new
 *  message objects: a test can change them. */
export function recorded(name: RecordName, upTo?: number): Recorded[] {
  return steps(name)
    .slice(0, upTo)
    .flat()
    .map(({ message, frames }) => ({
      message: structuredClone(message),
      frames,
    }));
}

/** The messages of the step `step` (from 1) of the story of the record `name`. */
export function recordedStep(name: RecordName, step: number): Recorded[] {
  return recorded(name, step).slice(recorded(name, step - 1).length);
}

/** The last message of the type `type` in the first `upTo` steps of the record `name` (each
 *  step with no `upTo`). */
export function recordedOf<T extends ServerMessage["type"]>(
  name: RecordName,
  type: T,
  upTo?: number,
): Extract<ServerMessage, { type: T }> {
  const found = recorded(name, upTo)
    .map((r) => r.message)
    .filter((m): m is Extract<ServerMessage, { type: T }> => m.type === type);
  if (found.length === 0) throw new Error(`the record ${name} has no ${type}`);
  return found[found.length - 1];
}
