import { expect, test } from "vitest";
import type { JobMessage, JobState } from "#lib/link/protocol.ts";
import {
  added,
  FIRST_VIEW,
  firstView,
  keptView,
  partsComplete,
  settled,
  type FirstView,
  type FirstViewEvent,
} from "./first_view.ts";

/** Apply the events in order; the list of the events that gave a fit. */
function play(events: FirstViewEvent[], from: FirstView = FIRST_VIEW) {
  let state = from;
  const fits: string[] = [];
  for (const event of events) {
    const step = firstView(state, event);
    state = step.state;
    if (step.fit) fits.push(event.type);
  }
  return { state, fits };
}

const scene = (generation = 1): FirstViewEvent => ({
  type: "scene",
  generation,
});
/** The jobs are idle. `complete`: each part of the scene is drawn, or a job message came. */
const idle = (sceneHasParts = true, complete = true): FirstViewEvent => ({
  type: "settled",
  sceneHasParts,
  partsComplete: complete,
});

test("the first parts give the first fit, and a reference after the parts gives one more", () => {
  const { state, fits } = play([
    scene(),
    { type: "part" },
    { type: "part" },
    { type: "reference" },
  ]);
  expect(fits).toEqual(["part", "part", "reference"]);
  expect(state.phase).toBe("open");
});

test("nothing fits before the first scene", () => {
  expect(play([{ type: "part" }, { type: "reference" }]).fits).toEqual([]);
});

test("a move of the person ends the phase: a later reference or part gives no fit", () => {
  const { state, fits } = play([
    scene(),
    { type: "part" },
    { type: "person" },
    { type: "reference" },
    { type: "part" },
  ]);
  expect(fits).toEqual(["part"]);
  expect(state.phase).toBe("ended");
});

test("an act of the person before the first scene does not lose the first view", () => {
  const run = play([{ type: "person" }, scene(), { type: "part" }]);
  expect(run.fits).toEqual(["part"]);
  expect(run.state.phase).toBe("open");
});

test("idle jobs after a job message end the phase when a part is drawn, even when a part of the scene has no data", () => {
  // the scene has two parts; the data of one never comes; a job message came (complete)
  const { state, fits } = play([
    scene(),
    { type: "part" },
    idle(true, true),
    { type: "reference" },
  ]);
  expect(fits).toEqual(["part"]);
  expect(state.phase).toBe("ended");
});

test("idle jobs before any part is drawn keep the phase open; a scene with no part ends it", () => {
  expect(play([scene(), idle(true)]).state.phase).toBe("open");
  expect(play([scene(), idle(false)]).state.phase).toBe("ended");
});

test("a second scene (a later generation) gives no fit and ends the phase", () => {
  const { state, fits } = play([
    scene(1),
    { type: "part" },
    scene(2),
    { type: "part" },
  ]);
  expect(fits).toEqual(["part"]);
  expect(state.phase).toBe("ended");
  // the same generation again (a new connection) changes nothing
  expect(play([scene(1), scene(1), { type: "part" }]).fits).toEqual(["part"]);
});

const job = (id: number, state: JobState): JobMessage => ({
  type: "job",
  t_s: 0,
  id,
  name: `job ${id}`,
  state,
  fraction: null,
  message: null,
  thing: null,
  things: [],
});

test("settled: no job waits or runs, and each reference of the craft came", () => {
  const things = [
    "parts_a",
    "references.hull",
    "frames.main",
    "references.planform",
  ];
  // kept references, no job: not settled until both references came
  expect(settled([], things, [])).toBe(false);
  expect(settled([], things, ["hull"])).toBe(false);
  expect(settled([], things, ["hull", "planform"])).toBe(true);
  // a job that waits or runs keeps it open; ended jobs do not
  expect(settled([job(1, "running")], things, ["hull", "planform"])).toBe(
    false,
  );
  expect(settled([job(1, "waiting")], things, ["hull", "planform"])).toBe(
    false,
  );
  expect(
    settled([job(1, "done"), job(2, "failed"), job(3, "stopped")], things, [
      "hull",
      "planform",
    ]),
  ).toBe(true);
  // a craft with no reference and no job is settled at once
  expect(settled([], ["parts_a"], [])).toBe(true);
});

test("a craft with no reference and three parts: the phase ends only after the third part, which gives a fit", () => {
  // the record order: scene, then each part; no job message. The jobs are idle (none) at
  // each part, but the parts are not complete until the third is drawn.
  const { state, fits } = play([
    scene(),
    { type: "part" },
    idle(true, false),
    { type: "part" },
    idle(true, false),
    { type: "part" },
    idle(true, true),
  ]);
  expect(fits).toEqual(["part", "part", "part"]);
  expect(state.phase).toBe("ended");
});

test("a part of the scene that never comes and no job message: the phase stays open, a late part still fits, a move of the person ends it", () => {
  let run = play([scene(), { type: "part" }, idle(true, false)]);
  expect(run.state.phase).toBe("open");
  run = play([{ type: "part" }, idle(true, false)], run.state);
  expect(run.fits).toEqual(["part"]);
  expect(run.state.phase).toBe("open");
  expect(play([{ type: "person" }], run.state).state.phase).toBe("ended");
});

test("a job message came and the jobs are idle: the phase ends with a part missing", () => {
  const run = play([scene(), { type: "part" }, idle(true, true)]);
  expect(run.state.phase).toBe("ended");
});

test("partsComplete: each part of the scene is drawn, or a job message came", () => {
  expect(partsComplete(["a", "b", "c"], ["a", "b"], [])).toBe(false);
  expect(partsComplete(["a", "b", "c"], ["c", "a", "b"], [])).toBe(true);
  expect(partsComplete(["a", "b"], ["a"], [job(1, "done")])).toBe(true);
  expect(partsComplete([], [], [])).toBe(true);
});

test("added: true when a name is new, also when another name went", () => {
  expect(added(new Set(["a"]), ["a"])).toBe(false);
  expect(added(new Set(["a"]), ["a", "b"])).toBe(true);
  // one object removed and one added: the count stays, the event comes
  expect(added(new Set(["a", "b"]), ["a", "c"])).toBe(true);
  expect(added(new Set(["a", "b"]), ["a"])).toBe(false);
});

test("a change of the covered rectangles fits while the phase is open and a part is drawn", () => {
  expect(play([scene(), { type: "covers" }]).fits).toEqual([]); // nothing drawn yet
  const run = play([scene(), { type: "part" }, { type: "covers" }]);
  expect(run.fits).toEqual(["part", "covers"]);
  const ended = play([{ type: "person" }, { type: "covers" }], run.state);
  expect(ended.fits).toEqual([]);
});

test("the view that a tab keeps when it is left: none while the first view is open, the camera after it ended", () => {
  const camera = { at: 1 };
  expect(keptView(FIRST_VIEW, camera)).toBe(null);
  const open = firstView(FIRST_VIEW, { type: "scene", generation: 1 }).state;
  expect(keptView(open, camera)).toBe(null); // the camera is not yet the fit of all
  const ended = firstView(open, { type: "person" }).state;
  expect(keptView(ended, camera)).toBe(camera);
});
