import { expect, test } from "vitest";
import type { SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { framesUnder, isolation, marked } from "./sets.ts";
import { craftScene } from "./tab_scene.ts";

const scene = craftScene(
  recorded().find((r) => r.message.type === "scene")!.message as SceneMessage,
);
const sorted = (set: Set<string> | undefined) => [...(set ?? [])].sort();

test("the frames under a frame: itself and each child frame, from the parents of the scene", () => {
  expect(sorted(framesUnder(scene, "yaw_port"))).toEqual([
    "rake_port",
    "yaw_port",
  ]);
  expect(sorted(framesUnder(scene, "body"))).toEqual(
    scene.frames.map((f) => f.name).sort(),
  );
  expect(sorted(framesUnder(scene, "no_such"))).toEqual([]);
});

test("isolate a frame: the parts on it and on its child frames, and their frames", () => {
  // rudder_port and elevator_port are on rake_port, a child of yaw_port
  const shown = isolation(scene, ["frames.yaw_port"])!;
  expect(sorted(shown.parts)).toEqual(["elevator_port", "rudder_port"]);
  expect(sorted(shown.frames)).toEqual(["rake_port", "yaw_port"]);
  expect(sorted(shown.references)).toEqual([]);
  // a part: itself and the frame that carries it
  const part = isolation(scene, ["rudder_port"])!;
  expect(sorted(part.parts)).toEqual(["rudder_port"]);
  expect(sorted(part.frames)).toEqual(["rake_port"]);
  expect(sorted(isolation(scene, ["references.planform"])!.references)).toEqual(
    ["planform"],
  );
  expect(isolation(scene, null)).toBe(null);
});

test("the marks of a selection: a part, a frame with what it carries, a reference, a servo by its signal", () => {
  expect(sorted(marked(scene, ["rudder_port"]).parts)).toEqual(["rudder_port"]);
  const frame = marked(scene, ["frames.yaw_port"]);
  expect(sorted(frame.parts)).toEqual(["elevator_port", "rudder_port"]);
  expect(sorted(frame.frames)).toEqual(["yaw_port"]); // its own mark
  const reference = marked(scene, ["references.planform"]);
  expect(sorted(reference.parts)).toEqual([]); // no part is dimmed
  expect(sorted(reference.references)).toEqual(["planform"]);
  // the servo rake_port drives the frame rake_port (signal rake_port.angle)
  const servo = marked(scene, ["rake_port"]);
  expect(sorted(servo.frames)).toEqual(["rake_port"]);
  expect(sorted(servo.parts)).toEqual(["elevator_port", "rudder_port"]);
  // the servo of a flap drives no frame: nothing is marked
  const flap = marked(scene, ["front_flap_port"]);
  expect(flap.parts.size + flap.frames.size + flap.references.size).toBe(0);
});
