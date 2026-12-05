import { expect, test } from "vitest";
import type {
  JobMessage,
  PictureMessage,
  ServerMessage,
  SolveMessage,
} from "#lib/link/protocol.ts";
import { madeSolve } from "#lib/testing/made.ts";
import { recordedStep } from "#lib/testing/record.ts";
import { KEPT_PICTURES, PictureTimes } from "./times.ts";

test("the times keep the last 200 pictures only, and the newest still gets its marks", () => {
  expect(KEPT_PICTURES).toBe(200);
  const times = new PictureTimes();
  const kept = times.pictures;
  for (let number = 1; number <= 250; number += 1)
    times.message(picture(number, "loading"), number);
  expect(times.pictures).toBe(kept); // the same list, made shorter
  expect(times.pictures.length).toBe(200);
  expect(times.pictures[0].picture).toBe(51);
  times.message(picture(250, "shape"), 300);
  times.frame(310);
  expect(times.pictures[199]).toMatchObject({
    picture: 250,
    shape_ms: 300,
    frame_ms: 310,
  });
});

/** The `picture` message of the picture `number` in the step `state`. */
function picture(
  number: number,
  state: PictureMessage["state"],
  cause: PictureMessage["cause"] = "file",
): PictureMessage {
  return { type: "picture", picture: number, state, cause, files: [], t_s: 0 };
}

/** The `solve` message of the picture `number` with the mesh in the step `state`. */
function solve(
  number: number,
  state: SolveMessage["mesh"]["state"],
): SolveMessage {
  const made = madeSolve([], number);
  return { ...made, mesh: { ...made.mesh, state } };
}

test("loading, then shape, then a frame give the three times in order", () => {
  const times = new PictureTimes();
  times.message(picture(1, "loading", "open"), 10);
  times.message(picture(1, "shape", "open"), 20);
  times.frame(30);
  times.frame(40); // a later frame changes nothing
  expect(times.pictures).toEqual([
    {
      picture: 1,
      cause: "open",
      files: [],
      loading_ms: 10,
      scene_ms: null,
      parts: [],
      shape_ms: 20,
      frame_ms: 30,
      next_frame_ms: null,
      mesh_ms: null,
      mesh_frame_ms: null,
      complete_ms: null,
      failed_ms: null,
      jobs: {},
    },
  ]);
  // the held messages of a new link change no mark
  times.message(picture(1, "shape", "open"), 50);
  times.frame(60);
  expect(times.pictures[0].shape_ms).toBe(20);
  expect(times.pictures[0].frame_ms).toBe(30);
});

test("a frame before shape does not count", () => {
  const times = new PictureTimes();
  times.message(picture(1, "loading"), 10);
  times.frame(15);
  expect(times.pictures[0].frame_ms).toBe(null);
  times.message(picture(1, "shape"), 20);
  times.frame(25);
  expect(times.pictures[0].frame_ms).toBe(25);
});

test("a solve with the mesh waiting sets no mesh time; the current mesh and its frame do", () => {
  const times = new PictureTimes();
  times.message(picture(1, "loading"), 10);
  times.message(picture(1, "shape"), 20);
  times.frame(30);
  times.message(solve(1, "waiting"), 40);
  times.frame(45);
  expect(times.pictures[0].mesh_ms).toBe(null);
  expect(times.pictures[0].mesh_frame_ms).toBe(null);
  times.message(solve(1, "current"), 50);
  times.frame(60);
  times.frame(70);
  expect(times.pictures[0].mesh_ms).toBe(50);
  expect(times.pictures[0].mesh_frame_ms).toBe(60);
});

test("a second picture gets its own entry", () => {
  const times = new PictureTimes();
  times.message(picture(1, "loading", "open"), 10);
  times.message(picture(1, "shape", "open"), 20);
  times.frame(30);
  times.message(picture(2, "loading", "param"), 100);
  times.frame(105); // the second picture has no shape yet
  times.message(picture(2, "shape", "param"), 110);
  times.frame(120);
  expect(times.pictures.map((each) => each.picture)).toEqual([1, 2]);
  expect(times.pictures[0]).toMatchObject({ shape_ms: 20, frame_ms: 30 });
  expect(times.pictures[1]).toMatchObject({
    cause: "param",
    loading_ms: 100,
    shape_ms: 110,
    frame_ms: 120,
  });
});

test("a picture that a new link gets with no loading has its shape and its frame", () => {
  const times = new PictureTimes();
  times.message(picture(3, "shape", "param"), 20);
  times.frame(30);
  expect(times.pictures).toEqual([
    {
      picture: 3,
      cause: "param",
      files: [],
      loading_ms: null,
      scene_ms: null,
      parts: [],
      shape_ms: 20,
      frame_ms: 30,
      next_frame_ms: null,
      mesh_ms: null,
      mesh_frame_ms: null,
      complete_ms: null,
      failed_ms: null,
      jobs: {},
    },
  ]);
});

test("the live twist of the record: the mesh time at the solve with the mesh current, its frame after the lattices, and the complete time", () => {
  const times = new PictureTimes();
  const step = recordedStep("small", 5);
  let now = 0;
  for (const { message } of step) {
    now += 10;
    times.message(message, now);
    // the page draws a frame after each lattice (the view changed) and after the solve
    if (message.type === "lattice" || message.type === "solve")
      times.frame(now + 1);
  }
  const at = (type: string, state?: string) =>
    10 *
    (step.findIndex(
      ({ message }) =>
        message.type === type &&
        (state === undefined ||
          ("state" in message && message.state === state) ||
          ("mesh" in message && message.mesh.state === state)),
    ) +
      1);
  const [entry] = times.pictures;
  expect(entry.picture).toBe(5);
  expect(entry.shape_ms).toBe(at("picture", "shape"));
  expect(entry.mesh_ms).toBe(at("solve", "current"));
  expect(entry.mesh_frame_ms).toBe(at("solve", "current") + 1);
  expect(entry.complete_ms).toBe(at("picture", "complete"));
  expect(entry.mesh_ms!).toBeGreaterThan(at("lattice"));
});

test("an entry keeps the files of its first message, its scene, its parts, its jobs and a failed load", () => {
  const times = new PictureTimes();
  times.message({ ...picture(2, "loading"), files: ["front.foil"] }, 10);
  // the scene has the picture number; a part has none: it goes to the newest picture
  times.message({ type: "scene", picture: 2 } as unknown as ServerMessage, 20);
  times.message(part("front_foil"), 21);
  times.message(part("rudder"), 22);
  // a later message of the picture does not change its files
  times.message({ ...picture(2, "shape"), files: [] }, 30);
  times.message(job(2, "results", "running"), 40);
  times.message(job(2, "results", "running"), 45); // a second message changes no mark
  times.message(job(2, "results", "done"), 60);
  times.message(picture(3, "loading"), 70);
  times.message(picture(3, "failed"), 80);
  const [second, third] = times.pictures;
  expect(second).toMatchObject({
    files: ["front.foil"],
    scene_ms: 20,
    parts: ["front_foil", "rudder"],
    jobs: { "results running": 40, "results done": 60 },
  });
  expect(third).toMatchObject({ parts: [], failed_ms: 80, shape_ms: null });
});

test("the next animation frame after the frame of a shape is marked one time", () => {
  const times = new PictureTimes();
  times.message(picture(1, "loading"), 10);
  expect(times.frame(15)).toBe(false);
  times.message(picture(1, "shape"), 20);
  expect(times.frame(30)).toBe(true);
  expect(times.frame(35)).toBe(false); // the frame mark is set already
  times.nextFrame(47);
  times.nextFrame(63);
  expect(times.pictures[0]).toMatchObject({ frame_ms: 30, next_frame_ms: 47 });
});

test("a frame looks only at the newest picture and the one before it", () => {
  const times = new PictureTimes();
  // picture 1 has its shape and no frame yet when two newer pictures come
  times.message(picture(1, "loading"), 10);
  times.message(picture(1, "shape"), 20);
  times.message(picture(2, "loading"), 30);
  times.message(picture(3, "loading"), 40);
  times.message(picture(3, "shape"), 50);
  times.frame(60);
  expect(times.pictures.map((each) => each.frame_ms)).toEqual([null, null, 60]);
});

/** A `part` message of the part `name`. */
function part(name: string): ServerMessage {
  return { type: "part", name, digest: name, arrays: [], t_s: 0 };
}

/** A `job` message of the job `name` of the picture `number` in the state `state`. */
function job(
  number: number,
  name: string,
  state: JobMessage["state"],
): JobMessage {
  return {
    type: "job",
    id: 1,
    picture: number,
    name,
    state,
    fraction: null,
    message: null,
    thing: null,
    things: [],
    t_s: 0,
  };
}
