import { expect, test } from "vitest";
import { recordedOf, type RecordName } from "#lib/testing/record.ts";
import {
  craftScene,
  frameOfThing,
  framesUnder,
  isolation,
  marked,
  thingOfFrame,
  viewedThings,
} from "./sets.ts";

const scene = craftScene(recordedOf("minipoc", "scene"));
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
  expect(
    sorted(isolation(scene, ["references.MINIPOC_2m_cut"])!.references),
  ).toEqual(["MINIPOC_2m_cut"]);
  // a thing with nothing drawn (an actuator) isolates nothing
  const actuator = isolation(scene, ["actuators.rake_port"])!;
  expect(actuator.parts.size + actuator.frames.size).toBe(0);
  expect(isolation(scene, null)).toBe(null);
});

test("the marks of a selection: a part, a frame with what it carries, a reference; nothing for another thing", () => {
  expect(sorted(marked(scene, ["rudder_port"]).parts)).toEqual(["rudder_port"]);
  const frame = marked(scene, ["frames.yaw_port"]);
  expect(sorted(frame.parts)).toEqual(["elevator_port", "rudder_port"]);
  expect(sorted(frame.frames)).toEqual(["yaw_port"]); // its own mark
  const reference = marked(scene, ["references.MINIPOC_2m_cut"]);
  expect(sorted(reference.parts)).toEqual([]); // no part is dimmed
  expect(sorted(reference.references)).toEqual(["MINIPOC_2m_cut"]);
  // a flap marks its own hinge (its key is flaps.<name>, the name of the scene); its foil is
  // not outlined (the flap is not the whole foil), it is only not dimmed
  const flap = marked(scene, ["flaps.flap_port"]);
  expect(sorted(flap.parts)).toEqual([]);
  expect(sorted(flap.plain)).toEqual(["front_foil"]);
  expect(sorted(flap.flaps)).toEqual(["flap_port"]);
  expect(sorted(flap.frames)).toEqual([]);
  // the flap and its foil: the foil is outlined
  expect(
    sorted(marked(scene, ["flaps.flap_port", "front_foil"]).parts),
  ).toEqual(["front_foil"]);
  // an actuator alone marks nothing: the page gives what it moves (viewedThings)
  for (const thing of ["actuators.rake_port", "solve"]) {
    const none = marked(scene, [thing]);
    expect(
      none.parts.size +
        none.frames.size +
        none.references.size +
        none.flaps.size,
    ).toBe(0);
  }
});

test("the things that the view marks for a selection: each selected thing, then what each selected actuator moves", () => {
  const craft = recordedOf("minipoc", "craft");
  expect(craft.things["actuators.rake_port"].moves).toEqual([
    "frames.rake_port",
  ]);
  expect(viewedThings(craft, ["actuators.rake_port", "front_foil"])).toEqual([
    "actuators.rake_port",
    "front_foil",
    "frames.rake_port",
  ]);
  expect(viewedThings(craft, ["actuators.flap_port"])).toEqual([
    "actuators.flap_port",
    "flaps.flap_port",
  ]);
  expect(viewedThings(craft, ["actuators.prop_port"])).toEqual([
    "actuators.prop_port",
    "prop_port",
  ]);
  // each key one time; no craft: the selection as it is
  expect(
    viewedThings(craft, ["frames.rake_port", "actuators.rake_port"]),
  ).toEqual(["frames.rake_port", "actuators.rake_port"]);
  expect(viewedThings(null, ["wing"])).toEqual(["wing"]);
});

for (const name of ["small", "minipoc"] as RecordName[])
  test(`the scene of the craft gives the thing of each frame: the key frames.<name> (${name})`, () => {
    const message = recordedOf(name, "scene");
    const craft = recordedOf(name, "craft");
    const made = craftScene(message);
    const frames = Object.keys(craft.things).filter((id) =>
      id.startsWith("frames."),
    );
    expect(frames.length).toBeGreaterThan(0);
    for (const id of frames) {
      const found = frameOfThing(made, id)!;
      expect(found.name).toBe(id.slice(7));
      expect(thingOfFrame(made, found.name)).toBe(id);
      expect(craft.things[id].kind).toBe("joint");
    }
    // the root frame is the body: it has no thing of the craft
    expect(thingOfFrame(made, "body")).toBe("frames.body");
    expect(craft.things["frames.body"]).toBe(undefined);
    expect(made.mass).toBe(message.mass);
    // the records of the scene are the records of the message: no copy
    expect(made.frames).toBe(message.frames);
    expect(made.parts).toBe(message.parts);
    // one scene of the craft for one message
    expect(craftScene(message)).toBe(made);
  });
