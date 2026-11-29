import { expect, test } from "vitest";
import type { SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  AXIS_LENGTH_M,
  frameSegments,
  hingeSegments,
  PIVOT_HALF_M,
  SceneMarks,
} from "./marks.ts";

const scene = recorded().find((r) => r.message.type === "scene")!
  .message as SceneMessage;

test("a frame: its pivot as a point (a cross of three short lines) and a revolute axis of 0.1 m", () => {
  const rake = scene.frames.find((f) => f.name === "rake_port")!;
  const segments = frameSegments(rake);
  expect(segments.length).toBe(4 * 6); // the cross, then the axis
  const [px, py, pz] = rake.pivot;
  // the axis: from pivot - 0.05 axis to pivot + 0.05 axis, in body axes
  const axis = Array.from(segments.subarray(18, 24));
  [px, py - AXIS_LENGTH_M / 2, pz, px, py + AXIS_LENGTH_M / 2, pz].forEach(
    (v, k) => expect(axis[k]).toBeCloseTo(v, 6),
  );
  // the first line of the cross is along x
  expect(segments[0]).toBeCloseTo(px - PIVOT_HALF_M, 6);
  expect(segments[3]).toBeCloseTo(px + PIVOT_HALF_M, 6);
  // the body frame has no joint: the cross only
  expect(frameSegments(scene.frames[0]).length).toBe(3 * 6);
});

test("the hinge lines of a part: one segment from hinge_a to hinge_b for each flap", () => {
  const foil = scene.parts.find((p) => p.name === "front_foil")!;
  const segments = hingeSegments(foil);
  expect(segments.length).toBe(2 * 6);
  expect(Array.from(segments.subarray(0, 6))).toEqual(
    Array.from(
      new Float32Array([...foil.flaps[0].hinge_a, ...foil.flaps[0].hinge_b]),
    ),
  );
  const rudder = scene.parts.find((p) => p.name === "rudder_port")!;
  expect(hingeSegments(rudder).length).toBe(0);
});

test("the marks follow the scene: one object for each frame and for each part with flaps", () => {
  const marks = new SceneMarks();
  expect(marks.sync(scene)).toBe(true);
  expect([...marks.frames.keys()]).toEqual(scene.frames.map((f) => f.name));
  expect([...marks.hinges.keys()]).toEqual(["front_foil"]);
  expect(marks.group.children.length).toBe(scene.frames.length + 1);
  expect(marks.sync(scene)).toBe(false); // the same scene: no change
  expect(marks.sync(null)).toBe(true);
  expect(marks.group.children.length).toBe(0);
  marks.dispose();
});
