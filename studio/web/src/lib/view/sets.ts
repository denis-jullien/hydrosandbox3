// The sets of drawn things that an isolation shows and that a selection marks, from the scene
// of the tab (tab_scene.ts). A thing is a key of the things of the tab: a part, a servo, a
// shaft, a frame or a reference (`references.<name>`). The frame of a thing and the servo or
// the shaft of a signal are links of the scene of the tab (`frameOfThing`, `drives`): this file
// has no rule of the names. The frame tree comes from `frames[].parent`.
import type { TabScene } from "./tab_scene.ts";
import { drives, frameOfThing } from "./tab_scene.ts";

/** Names of drawn things: parts, frames (their marks), references. */
export type DrawnSets = {
  parts: Set<string>;
  frames: Set<string>;
  references: Set<string>;
};

/** The root frame of the scene (the frame with no parent): the frame of the body, or the frame
 *  that carries a piece. Null with no such frame. */
export function rootFrame(scene: Pick<TabScene, "frames">): string | null {
  return scene.frames.find((f) => f.parent === null)?.name ?? null;
}

/** The frame `name` and each frame under it (its children, their children, ...). Empty when
 *  the scene has no such frame. */
export function framesUnder(scene: TabScene | null, name: string): Set<string> {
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
function partsOn(scene: TabScene | null, frames: Set<string>): Set<string> {
  return new Set(
    (scene?.parts ?? []).filter((p) => frames.has(p.frame)).map((p) => p.name),
  );
}

/** The frames whose signal the servo `name` drives. */
export function drivenFrames(scene: TabScene | null, name: string): string[] {
  return (scene?.frames ?? [])
    .filter((f) => drives(scene, f.signal, name))
    .map((f) => f.name);
}

/** The parts of the scene with a flap whose signal the servo `name` drives (the scene names
 *  no flap, only its signal). */
export function drivenParts(scene: TabScene | null, name: string): string[] {
  return (scene?.parts ?? [])
    .filter((p) => p.flaps.some((flap) => drives(scene, flap.signal, name)))
    .map((p) => p.name);
}

/** The propellers whose signal the shaft `name` drives (design 8: "a propeller or a
 *  shaft"). */
export function drivenPropellers(
  scene: TabScene | null,
  name: string,
): string[] {
  return (scene?.propellers ?? [])
    .filter((p) => drives(scene, p.signal, name))
    .map((p) => p.name);
}

/**
 * What an isolation shows: each isolated part with the frame that carries it; each isolated
 * frame with the frames under it and the parts on them; each isolated reference. A servo
 * isolates the frames that it drives. Null when nothing is isolated.
 */
export function isolation(
  scene: TabScene | null,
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
      } else {
        for (const driven of drivenFrames(scene, thing)) addFrame(driven);
      }
    }
  }
  return shown;
}

/**
 * What a selection marks in the view: a selected part; a selected frame marks its own mark and
 * the parts on it and on the frames under it; a selected reference marks that reference (no
 * part); a servo marks the frames that it drives as a frame does; a servo of a flap and a shaft
 * drive no frame and mark nothing.
 */
export function marked(
  scene: TabScene | null,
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
    else for (const driven of drivenFrames(scene, thing)) addFrame(driven);
  }
  return sets;
}
