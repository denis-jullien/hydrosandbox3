// The first view of the session: the rule that tells when the code moves the camera.
//
// The phase starts at the first scene of the session. While it is open, each new part and each
// new reference that is drawn gives a fit (the three-quarter view, fitted to all that is drawn).
// The phase ends at the first of:
//   - an action of the person on the camera (a drag, a zoom, a pan, a button of the view bar,
//     the camera switch);
//   - the session is settled (`settled`: no job waits or runs, and each reference of the craft
//     came) and a part is drawn (or the scene has no part);
//   - a scene of a later generation (that scene gives no fit).
// After the end, only the person moves the camera.
//
// A part of the scene whose data never comes does not keep the phase open: the end needs only
// one part drawn. When no part is drawn at all, the phase stays open; the first part that comes
// then gives the first view (until that, nothing is shown).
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
  /** The session is settled (see `settled`). */
  | { type: "settled"; sceneHasParts: boolean }
  /** The person moved the camera. */
  | { type: "person" };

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
      return ended;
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
    case "settled":
      if (state.phase !== "open") return same;
      return state.drawn || !event.sceneHasParts ? ended : same;
  }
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
