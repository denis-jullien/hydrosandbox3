// The recorded crafts of the text panel (scripts/record_studio_session.py), for the unit tests in
// node: the `session` message (the files and their text) and the last `craft` message of the
// session of a top file. `minipoc`: vessels/minipoc/minipoc.yaml after its measures.
// `mistake_key`: tests/craft/data/guide/mistake_key.yaml, a craft with an error of the text.
// `cat_mass`: tests/craft/data/guide/cat_mass.yaml, the catamaran with point masses and a radar.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { CraftMessage, SessionMessage } from "#lib/link/protocol.ts";

const FOLDER = dirname(fileURLToPath(import.meta.url));

export type RecordedCraft = { session: SessionMessage; craft: CraftMessage };

/** The record `name`. */
export function recordedCraft(
  name: "minipoc" | "mistake_key" | "cat_mass",
): RecordedCraft {
  return JSON.parse(
    readFileSync(join(FOLDER, name, "craft.json"), "utf-8"),
  ) as RecordedCraft;
}

/** The text of the file `path` of `record`. */
export function textOf(record: RecordedCraft, path: string): string {
  const file = record.session.files.find((f) => f.path === path);
  if (file === undefined) throw new Error(`no file ${path} in the record`);
  return file.text;
}
