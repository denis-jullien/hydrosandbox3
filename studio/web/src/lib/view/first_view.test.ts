import { expect, test } from "vitest";
import type { JobMessage, JobState } from "#lib/link/protocol.ts";
import {
  FIRST_VIEW,
  firstView,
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
const idle = (sceneHasParts = true): FirstViewEvent => ({
  type: "settled",
  sceneHasParts,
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

test("a move of the person before the first scene: the first scene gives no fit", () => {
  expect(play([{ type: "person" }, scene(), { type: "part" }]).fits).toEqual(
    [],
  );
});

test("idle jobs end the phase when a part is drawn, even when a part of the scene has no data", () => {
  // the scene has two parts; the data of one never comes
  const { state, fits } = play([
    scene(),
    { type: "part" },
    idle(),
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
