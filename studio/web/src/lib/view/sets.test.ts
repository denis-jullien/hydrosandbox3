import { expect, test } from "vitest";
import type {
  SceneFrame,
  SceneMessage,
  ScenePart,
} from "#lib/link/protocol.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import { recorded, recordedScene } from "#lib/testing/record.ts";
import {
  craftScene,
  drivenFrames,
  drivenParts,
  drivenPropellers,
  frameOfThing,
  framesUnder,
  isolation,
  marked,
  thingOfFrame,
} from "./sets.ts";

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

const catMass = recordedScene("cat_mass");

/** The MiniPOC with the frames of its joints and the flaps of its front foil (the record has
 *  no scene: minipocScene gives its propellers and its radars). */
const minipoc = (() => {
  const { craft, scene } = minipocScene();
  const frame = (name: string, parent: string, signal: string): SceneFrame => ({
    name,
    parent,
    kind: "revolute",
    pivot: [0, 0, 0],
    axis: [0, 0, 1],
    limits_rad: null,
    signal,
  });
  const foil: ScenePart = {
    name: "front_foil",
    kind: "foil",
    frame: "body",
    hash: "",
    end_faces: [],
    flaps: ["flap_port.angle", "flap_stbd.angle"].map((signal) => ({
      signal,
      hinge_a: [0, 0, 0],
      hinge_b: [0, 1, 0],
      eta: [0, 1],
    })),
  };
  const full: SceneMessage = {
    ...scene,
    frames: [
      ...scene.frames,
      frame("aft_yaw_stbd", "body", "yaw_stbd.angle"),
      frame("aft_rake_stbd", "aft_yaw_stbd", "rake_stbd.angle"),
      frame("aft_yaw_port", "body", "yaw_port.angle"),
      frame("aft_rake_port", "aft_yaw_port", "rake_port.angle"),
    ],
    parts: [foil],
  };
  return { scene: full, craft };
})();

// The rules of the names that `craftScene` holds: the frame of a thing by the prefix of its id,
// and the owner of a signal by its first step.
const frameByPrefix = (scene: SceneMessage, thing: string) =>
  thing.startsWith("frames.")
    ? scene.frames.find((f) => f.name === thing.slice(7))
    : undefined;
const drivesByStep = (signal: string | null, name: string) =>
  signal !== null && signal.split(".")[0] === name;

for (const [name, { scene, craft }] of [
  ["cat_mass", catMass],
  ["minipoc", minipoc],
] as const)
  test(`the scene of the craft gives the links of the rules of the names for each frame thing and each signal (${name})`, () => {
    const made = craftScene(scene);
    const frames = Object.entries(craft.things).filter(
      ([, t]) => t.kind === "frame",
    );
    expect(frames.length).toBeGreaterThan(0);
    for (const [id] of frames) {
      expect(frameOfThing(made, id)).toBe(frameByPrefix(scene, id));
      const found = frameByPrefix(scene, id);
      if (found) expect(thingOfFrame(made, found.name)).toBe(id);
    }
    for (const f of scene.frames)
      expect(thingOfFrame(made, f.name)).toBe(`frames.${f.name}`);
    const drivers = Object.entries(craft.things).filter(([, t]) =>
      ["servo", "shaft"].includes(t.kind),
    );
    expect(drivers.length).toBeGreaterThan(0);
    for (const [id] of drivers) {
      expect(drivenFrames(made, id)).toEqual(
        scene.frames
          .filter((f) => drivesByStep(f.signal, id))
          .map((f) => f.name),
      );
      expect(drivenParts(made, id)).toEqual(
        scene.parts
          .filter((p) => p.flaps.some((flap) => drivesByStep(flap.signal, id)))
          .map((p) => p.name),
      );
      expect(drivenPropellers(made, id)).toEqual(
        scene.propellers
          .filter((p) => drivesByStep(p.signal, id))
          .map((p) => p.name),
      );
    }
    expect(made.mass).toBe(scene.mass);
    // the records of the scene are the records of the message: no copy
    expect(made.frames).toBe(scene.frames);
    expect(made.parts).toBe(scene.parts);
    // one scene of the craft for one message
    expect(craftScene(scene)).toBe(made);
  });
