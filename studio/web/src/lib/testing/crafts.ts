// The recorded crafts of the text panel (scripts/record_studio_session.py), for the unit tests in
// node: the `session` message (the files and their text) and the last `craft` message of the
// session of a top file. `minipoc`: vessels/minipoc/minipoc.yaml after its measures.
// `mistake_key`: tests/craft/data/guide/mistake_key.yaml, a craft with an error of the text.
// `cat_mass`: tests/craft/data/guide/cat_mass.yaml, the catamaran with point masses and a radar.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  TOP,
  type CraftMessage,
  type Matrix3,
  type SceneMessage,
  type SessionMessage,
  type Thing,
  type Vector3,
} from "#lib/link/protocol.ts";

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

/**
 * The MiniPOC record with a `scene` message for its propellers and its radars. The record has
 * no scene (the session of the MiniPOC reads two large references), so the scene is made here
 * from the results of the keys of its things: no frame but the body, no part, no point mass.
 * The signal of a propeller is `<shaft>.speed`, as the server sends it. The totals are the
 * body (the MiniPOC has no point mass): its inertia is diagonal, so the principal axes are the
 * body axes and each radius of gyration is sqrt(I / m) (uicker2017 section 12.3).
 */
export function minipocScene(): RecordedCraft & { scene: SceneMessage } {
  const record = recordedCraft("minipoc");
  const things = Object.entries(record.craft.things);
  const keyOf = (thing: Thing, key: string) =>
    thing.keys.find((k) => k.key === key);
  const result = (thing: Thing, key: string) => keyOf(thing, key)!.result!;
  const vector = (thing: Thing, key: string): Vector3 => [
    result(thing, `${key}.0`),
    result(thing, `${key}.1`),
    result(thing, `${key}.2`),
  ];
  const ofKind = (kind: string) =>
    things.filter(([, thing]) => keyOf(thing, "kind")?.text === kind);
  const body = record.craft.things[`${TOP}body`];
  const mass_kg = result(body, "mass_kg");
  const row = (k: number): Vector3 => [
    result(body, `inertia_cg_kgm2.${k}.0`),
    result(body, `inertia_cg_kgm2.${k}.1`),
    result(body, `inertia_cg_kgm2.${k}.2`),
  ];
  const inertia: Matrix3 = [row(0), row(1), row(2)];
  const cg_m = vector(body, "cg_m");
  const scene: SceneMessage = {
    type: "scene",
    t_s: 0,
    generation: 1,
    plan_is_display: false,
    frames: [
      {
        name: "body",
        parent: null,
        kind: null,
        pivot: [0, 0, 0],
        axis: null,
        limits_rad: null,
        signal: null,
      },
    ],
    propellers: ofKind("propeller").map(([name, thing]) => ({
      name,
      centre_m: vector(thing, "position_m"),
      axis: vector(thing, "axis"),
      diameter_m: result(thing, "diameter_m"),
      frame: keyOf(thing, "frame")!.text!,
      signal: `${keyOf(thing, "shaft")!.text}.speed`,
    })),
    mass: {
      body: { mass_kg, cg_m, inertia_cg_kgm2: inertia },
      total: {
        mass_kg,
        cg_m,
        inertia_cg_kgm2: inertia,
        axes: [
          [1, 0, 0],
          [0, 1, 0],
          [0, 0, 1],
        ],
        gyration_m: [0, 1, 2].map((k) =>
          Math.sqrt(inertia[k][k] / mass_kg),
        ) as Vector3,
      },
    },
    point_masses: [],
    radars: ofKind("radar").map(([name, thing]) => ({
      name,
      position_m: vector(thing, "position_m"),
      boresight: vector(thing, "boresight"),
      frame: keyOf(thing, "frame")!.text!,
    })),
    parts: [],
    pieces: {}, // no part: no scene of a piece
  };
  return { ...record, scene };
}
