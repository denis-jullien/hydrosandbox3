// The scene of the craft with its links (`craftScene`), and the sets of drawn things that an
// isolation shows and that a selection marks. A thing is a key of the things of the craft: a
// part, a frame (`frames.<name>`) or a reference (`references.<name>`). The frame of a thing is
// a link of the scene (`frameOfThing`): only `craftScene` has a rule of the names. The frame
// tree comes from `frames[].parent`.
import type { SceneFrame, SceneMessage } from "#lib/link/protocol.ts";

/** The part of the craft that a part of the scene draws: its name (the `part` message with
 *  the arrays) and its place in the parts of the scene (the colour of the part). */
export type CraftPart = { name: string; index: number };

/**
 * The scene that the view and the cards read: the scene message, with the links that the page
 * reads in place of a rule of the names:
 *   - `frameThings`: the thing of each frame;
 *   - `craftParts`: the part whose `part` message has the arrays of each part, and its place in
 *     the scene;
 *   - `scale_kg`: the total mass of the craft, the scale of the balls of the point masses (NaN
 *     when the totals are not finite: then no ball).
 */
export type CraftScene = SceneMessage & {
  scale_kg: number;
  craftParts: ReadonlyMap<string, CraftPart>;
  frameThings: ReadonlyMap<string, string>;
};

const finite = (v: unknown): boolean =>
  typeof v === "number" && Number.isFinite(v);

const crafts = new WeakMap<SceneMessage, CraftScene>();

/**
 * The scene of the craft: the scene message with its links. The link comes from the rule of the
 * keys of the things (protocol.ts, `CraftMessage`): the thing of a frame (a joint or a mount) is
 * `frames.<name>`. This is the one place to change for a rule of the names. One scene of the
 * craft for each message. No array of the message is copied or changed.
 */
export function craftScene(scene: SceneMessage): CraftScene {
  const known = crafts.get(scene);
  if (known !== undefined) return known;
  const total = scene.mass.total;
  const totalOk = finite(total.mass_kg) && total.cg_m.every((v) => finite(v));
  const made: CraftScene = {
    ...scene,
    scale_kg: totalOk ? total.mass_kg : NaN,
    craftParts: new Map(
      scene.parts.map((p, index) => [p.name, { name: p.name, index }]),
    ),
    frameThings: new Map(scene.frames.map((f) => [f.name, `frames.${f.name}`])),
  };
  crafts.set(scene, made);
  return made;
}

/** The frame of the thing `thing` in `scene`, or undefined. */
export function frameOfThing(
  scene: CraftScene | null,
  thing: string,
): SceneFrame | undefined {
  return scene?.frames.find((f) => scene.frameThings.get(f.name) === thing);
}

/** The thing of the frame `name` of `scene`, or undefined. */
export function thingOfFrame(
  scene: CraftScene | null,
  name: string,
): string | undefined {
  return scene?.frameThings.get(name);
}

/** Names of drawn things: parts, frames (their marks), references. */
export type DrawnSets = {
  parts: Set<string>;
  frames: Set<string>;
  references: Set<string>;
};

/** The root frame of the scene (the frame with no parent): the frame of the body. Null with no
 *  such frame. */
export function rootFrame(scene: Pick<CraftScene, "frames">): string | null {
  return scene.frames.find((f) => f.parent === null)?.name ?? null;
}

/** The frame `name` and each frame under it (its children, their children, ...). Empty when
 *  the scene has no such frame. */
export function framesUnder(
  scene: CraftScene | null,
  name: string,
): Set<string> {
  const frames = scene?.frames ?? [];
  if (!frames.some((f) => f.name === name)) return new Set();
  const under = new Set([name]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const frame of frames) {
      if (
        frame.parent !== null &&
        under.has(frame.parent) &&
        !under.has(frame.name)
      ) {
        under.add(frame.name);
        grew = true;
      }
    }
  }
  return under;
}

/** The parts of the scene on one of `frames`. */
function partsOn(scene: CraftScene | null, frames: Set<string>): Set<string> {
  return new Set(
    (scene?.parts ?? []).filter((p) => frames.has(p.frame)).map((p) => p.name),
  );
}

/**
 * What an isolation shows: each isolated part with the frame that carries it; each isolated
 * frame with the frames under it and the parts on them; each isolated reference. Null when
 * nothing is isolated.
 */
export function isolation(
  scene: CraftScene | null,
  isolated: readonly string[] | null,
): DrawnSets | null {
  if (isolated === null) return null;
  const shown: DrawnSets = {
    parts: new Set(),
    frames: new Set(),
    references: new Set(),
  };
  const addFrame = (name: string) => {
    const under = framesUnder(scene, name);
    for (const frame of under) shown.frames.add(frame);
    for (const part of partsOn(scene, under)) shown.parts.add(part);
  };
  for (const thing of isolated) {
    const frame = frameOfThing(scene, thing);
    if (thing.startsWith("references.")) {
      shown.references.add(thing.slice(11));
    } else if (frame !== undefined) {
      addFrame(frame.name);
    } else {
      const part = scene?.parts.find((p) => p.name === thing);
      if (part) {
        shown.parts.add(part.name);
        shown.frames.add(part.frame);
      }
    }
  }
  return shown;
}

/**
 * What a selection marks in the view: a selected part; a selected frame marks its own mark and
 * the parts on it and on the frames under it; a selected reference marks that reference (no
 * part). Another thing marks nothing.
 */
export function marked(
  scene: CraftScene | null,
  selected: readonly string[],
): DrawnSets {
  const sets: DrawnSets = {
    parts: new Set(),
    frames: new Set(),
    references: new Set(),
  };
  const addFrame = (name: string) => {
    sets.frames.add(name);
    for (const part of partsOn(scene, framesUnder(scene, name)))
      sets.parts.add(part);
  };
  for (const thing of selected) {
    const frame = frameOfThing(scene, thing);
    if (thing.startsWith("references.")) sets.references.add(thing.slice(11));
    else if (frame !== undefined) addFrame(frame.name);
    else if (scene?.parts.some((p) => p.name === thing)) sets.parts.add(thing);
  }
  return sets;
}
