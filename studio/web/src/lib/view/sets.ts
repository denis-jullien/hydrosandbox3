// The sets of drawn things that an isolation shows and that a selection marks, from the
// `scene` message. A thing is a key of `craft.things`: a part (its final name), a servo, a
// shaft, `frames.<name>` or `references.<name>`. The frame tree comes from `frames[].parent`.
// One rule gives what a servo or a shaft drives: the things whose signal is a signal of it.
import type { SceneMessage } from "#lib/link/protocol.ts";

/** Names of drawn things: parts, frames (their marks), references. */
export type DrawnSets = {
  parts: Set<string>;
  frames: Set<string>;
  references: Set<string>;
};

/** The root frame of the scene (the frame with no parent): the frame of the body. Null with no
 *  such frame. */
export function rootFrame(scene: SceneMessage): string | null {
  return scene.frames.find((f) => f.parent === null)?.name ?? null;
}

/** The frame `name` and each frame under it (its children, their children, ...). Empty when
 *  the scene has no such frame. */
export function framesUnder(
  scene: SceneMessage | null,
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
function partsOn(scene: SceneMessage | null, frames: Set<string>): Set<string> {
  return new Set(
    (scene?.parts ?? []).filter((p) => frames.has(p.frame)).map((p) => p.name),
  );
}

/** True when `signal` is a signal of the servo or the shaft `name` (`<name>.angle`,
 *  `<name>.speed`). */
function drives(signal: string | null, name: string): boolean {
  return signal !== null && signal.split(".")[0] === name;
}

/** The frames whose signal a servo `name` drives (`<name>.angle`). */
export function drivenFrames(
  scene: SceneMessage | null,
  name: string,
): string[] {
  return (scene?.frames ?? [])
    .filter((f) => drives(f.signal, name))
    .map((f) => f.name);
}

/** The parts of the scene with a flap whose signal the servo `name` drives (the scene names
 *  no flap, only its signal). */
export function drivenParts(
  scene: SceneMessage | null,
  name: string,
): string[] {
  return (scene?.parts ?? [])
    .filter((p) => p.flaps.some((flap) => drives(flap.signal, name)))
    .map((p) => p.name);
}

/** The propellers whose signal the shaft `name` drives (`<name>.speed`, design 8: "a
 *  propeller or a shaft"). */
export function drivenPropellers(
  scene: SceneMessage | null,
  name: string,
): string[] {
  return (scene?.propellers ?? [])
    .filter((p) => drives(p.signal, name))
    .map((p) => p.name);
}

/**
 * What an isolation shows: each isolated part with the frame that carries it; each isolated
 * frame with the frames under it and the parts on them; each isolated reference. A servo
 * isolates the frames that it drives. Null when nothing is isolated.
 */
export function isolation(
  scene: SceneMessage | null,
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
    if (thing.startsWith("references.")) {
      shown.references.add(thing.slice(11));
    } else if (thing.startsWith("frames.")) {
      addFrame(thing.slice(7));
    } else {
      const part = scene?.parts.find((p) => p.name === thing);
      if (part) {
        shown.parts.add(part.name);
        shown.frames.add(part.frame);
      } else {
        for (const frame of drivenFrames(scene, thing)) addFrame(frame);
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
  scene: SceneMessage | null,
  selected: readonly string[],
): DrawnSets {
  const sets: DrawnSets = {
    parts: new Set(),
    frames: new Set(),
    references: new Set(),
  };
  const addFrame = (name: string) => {
    if (!(scene?.frames ?? []).some((f) => f.name === name)) return;
    sets.frames.add(name);
    for (const part of partsOn(scene, framesUnder(scene, name)))
      sets.parts.add(part);
  };
  for (const thing of selected) {
    if (thing.startsWith("references.")) sets.references.add(thing.slice(11));
    else if (thing.startsWith("frames.")) addFrame(thing.slice(7));
    else if (scene?.parts.some((p) => p.name === thing)) sets.parts.add(thing);
    else for (const frame of drivenFrames(scene, thing)) addFrame(frame);
  }
  return sets;
}
