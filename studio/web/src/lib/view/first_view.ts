// The first view of the session: the rule that tells when the code moves the camera.
//
// The phase starts at the first scene of the session. While it is open, each new part and each
// new reference that is drawn gives a fit (the three-quarter view, fitted to all that is drawn).
// The phase ends at the first of:
//   - an act of the person (`person`): an action on the camera (a drag, a zoom, a pan, a
//     button of the view bar, the camera switch), a selection (in the view, the tree or the
//     text) or a place of the cursor in the text: the person started to work, and the camera
//     must not move under him;
//   - the session is settled (`settled`: no job waits or runs, and each reference of the craft
//     came), the parts are complete (`partsComplete`) and a part is drawn (or the scene has no
//     part);
//   - a scene of a later generation (that scene gives no fit).
// While the phase is open and a part is drawn, a change of the rectangles that the cards
// cover (`covers`: the text card opens, closes or is made small, F9 hides or shows the cards)
// also gives a fit, so that a card does not lie on the craft.
// After the end, only the person moves the camera. An act of the person before the first scene
// (nothing is drawn yet) does not end the phase: the first scene still gets its first view.
//
// The parts are complete when each part of the scene is drawn, or when a job message came. The
// server sends the `part` messages of a scene just after the `scene` message, before any job:
// with no job message, idle jobs say nothing about the parts (a craft with no reference has
// no job at its first part). After a job message, a part of the scene whose data never came
// does not keep the phase open: the end needs only one part drawn. With no job message and a
// part that never comes, the phase stays open until the person moves the camera. When no part
// is drawn at all, the phase stays open; the first part that comes then gives the first view
// (until that, nothing is shown).
import { ENDED, type JobMessage } from "#lib/link/protocol.ts";

export type FirstView = {
  phase: "before" | "open" | "ended";
  /** The generation of the first scene, or null before it. */
  generation: number | null;
  /** True when a part was drawn in the phase. */
  drawn: boolean;
};

export type FirstViewEvent =
  /** A scene came. */
  | { type: "scene"; generation: number }
  /** A new part is drawn. */
  | { type: "part" }
  /** A new reference is drawn. */
  | { type: "reference" }
  /** The session is settled (see `settled`). `partsComplete`: see `partsComplete`. */
  | { type: "settled"; sceneHasParts: boolean; partsComplete: boolean }
  /** An act of the person: on the camera, on the selection, in the text. */
  | { type: "person" }
  /** The rectangles that the cards cover changed. */
  | { type: "covers" };

export const FIRST_VIEW: FirstView = {
  phase: "before",
  generation: null,
  drawn: false,
};

/** The state after `event`, and true when the page must fit the view now. */
export function firstView(
  state: FirstView,
  event: FirstViewEvent,
): { state: FirstView; fit: boolean } {
  const ended = { state: { ...state, phase: "ended" as const }, fit: false };
  const same = { state, fit: false };
  if (state.phase === "ended") return same;
  switch (event.type) {
    case "person":
      return state.phase === "before" ? same : ended;
    case "scene":
      if (state.phase === "before") {
        return {
          state: { ...state, phase: "open", generation: event.generation },
          fit: false,
        };
      }
      return event.generation === state.generation ? same : ended;
    case "part":
      if (state.phase !== "open") return same;
      return { state: { ...state, drawn: true }, fit: true };
    case "reference":
      return { state, fit: state.phase === "open" };
    case "covers":
      return { state, fit: state.phase === "open" && state.drawn };
    case "settled":
      if (state.phase !== "open" || !event.partsComplete) return same;
      return state.drawn || !event.sceneHasParts ? ended : same;
  }
}

/** The view that a tab of the page keeps when it is left (state/tabs.svelte.ts): none while
 *  the first view is open (the camera is not yet the fit of all, or it is a fit that a later
 *  part or reference changes), else the camera now. A tab with no kept view gets its first view
 *  again when it is entered. */
export function keptView<V>(state: FirstView, view: V): V | null {
  return state.phase === "ended" ? view : null;
}

/**
 * True when no job waits or runs and each reference of the craft has its `reference` message
 * (with arrays or with an error). `things`: the keys of the `things` of the craft (a reference
 * is `references.<name>`); `references`: the names of the references that came. A kept
 * reference comes from the store with no job: it counts as soon as its message came.
 */
export function settled(
  jobs: readonly JobMessage[],
  things: Iterable<string>,
  references: Iterable<string>,
): boolean {
  if (jobs.some((job) => !ENDED.includes(job.state))) return false;
  const came = new Set(references);
  for (const key of things) {
    if (key.startsWith("references.") && !came.has(key.slice(11))) return false;
  }
  return true;
}

/**
 * True when each part of the scene (`sceneParts`, their names) is drawn (`drawn`), or when a
 * job message came in this session (`jobs` is not empty).
 */
export function partsComplete(
  sceneParts: Iterable<string>,
  drawn: Iterable<string>,
  jobs: readonly JobMessage[],
): boolean {
  if (jobs.length > 0) return true;
  const have = new Set(drawn);
  for (const name of sceneParts) if (!have.has(name)) return false;
  return true;
}

/** True when `now` has a name that `before` does not have (a sync can remove one object and
 *  add another: the count stays, but a new object is drawn). */
export function added(
  before: ReadonlySet<string>,
  now: Iterable<string>,
): boolean {
  for (const name of now) if (!before.has(name)) return true;
  return false;
}
