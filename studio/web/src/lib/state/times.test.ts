import { expect, test } from "vitest";
import type { PictureMessage, SolveMessage } from "#lib/link/protocol.ts";
import { madeSolve } from "#lib/testing/made.ts";
import { recordedStep } from "#lib/testing/record.ts";
import { PictureTimes } from "./times.ts";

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
      loading_ms: 10,
      shape_ms: 20,
      frame_ms: 30,
      mesh_ms: null,
      mesh_frame_ms: null,
      complete_ms: null,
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
      loading_ms: null,
      shape_ms: 20,
      frame_ms: 30,
      mesh_ms: null,
      mesh_frame_ms: null,
      complete_ms: null,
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
