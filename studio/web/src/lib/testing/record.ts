// The recorded sessions of the guide catamaran and of its variant with the point masses and a
// radar (scripts/record_studio_session.py), for the unit tests in node: each message with the
// binary frames that come after it.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type {
  CraftMessage,
  SceneMessage,
  ServerMessage,
} from "#lib/link/protocol.ts";

const FOLDER = dirname(fileURLToPath(import.meta.url));

export type Recorded = { message: ServerMessage; frames: ArrayBuffer[] };

/** The messages of the record `name` in their order, each with its frames (one for each
 *  array). `cat`: tests/craft/data/guide/cat.yaml; `cat_mass`: cat_mass.yaml. */
export function recorded(name: "cat" | "cat_mass" = "cat"): Recorded[] {
  const folder = join(FOLDER, name);
  const messages = JSON.parse(
    readFileSync(join(folder, "session.json"), "utf-8"),
  ) as ServerMessage[];
  let next = 0;
  return messages.map((message) => {
    const count = "arrays" in message ? message.arrays.length : 0;
    const frames: ArrayBuffer[] = [];
    for (let i = 0; i < count; i += 1, next += 1) {
      const frame = `frame-${String(next).padStart(3, "0")}.bin`;
      const bytes = readFileSync(join(folder, frame));
      // a copy that starts at byte 0, as a websocket gives it
      frames.push(new Uint8Array(bytes).slice().buffer);
    }
    return { message, frames };
  });
}

/** The scene message and the last craft message of the record `name`. */
export function recordedScene(name: "cat" | "cat_mass" = "cat"): {
  scene: SceneMessage;
  craft: CraftMessage;
} {
  const messages = recorded(name).map((r) => r.message);
  const scene = messages.find((m): m is SceneMessage => m.type === "scene")!;
  const craft = messages.filter((m): m is CraftMessage => m.type === "craft");
  return { scene, craft: craft[craft.length - 1] };
}
