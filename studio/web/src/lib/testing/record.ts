// The recorded session of the guide catamaran (scripts/record_studio_session.py), for the unit
// tests in node: each message with the binary frames that come after it.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ServerMessage } from "#lib/link/protocol.ts";

const FOLDER = join(dirname(fileURLToPath(import.meta.url)), "cat");

export type Recorded = { message: ServerMessage; frames: ArrayBuffer[] };

/** The messages of the record in their order, each with its frames (one for each array). */
export function recorded(): Recorded[] {
  const messages = JSON.parse(
    readFileSync(join(FOLDER, "session.json"), "utf-8"),
  ) as ServerMessage[];
  let next = 0;
  return messages.map((message) => {
    const count = "arrays" in message ? message.arrays.length : 0;
    const frames: ArrayBuffer[] = [];
    for (let i = 0; i < count; i += 1, next += 1) {
      const name = `frame-${String(next).padStart(3, "0")}.bin`;
      const bytes = readFileSync(join(FOLDER, name));
      // a copy that starts at byte 0, as a websocket gives it
      frames.push(new Uint8Array(bytes).slice().buffer);
    }
    return { message, frames };
  });
}
