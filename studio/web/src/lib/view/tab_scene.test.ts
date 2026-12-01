import { expect, test } from "vitest";
import type {
  SceneFrame,
  SceneMessage,
  ScenePart,
} from "#lib/link/protocol.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import { recordedScene } from "#lib/testing/record.ts";
import { partFacts } from "#lib/panels/thing.ts";
import { drivenFrames, drivenParts, drivenPropellers, marked } from "./sets.ts";
import {
  axesOfTab,
  BODY_AXES,
  craftScene,
  frameOfThing,
  PIECE_AXES,
  referencesOfTab,
  sceneOfTab,
  thingOfFrame,
} from "./tab_scene.ts";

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

// The rules that the craft half of the builder took over (ruling P19), as they were in
// sets.ts, boxes.ts, ribbon.ts, thing.ts and PanelThing: the frame of a thing by the prefix of
// its id, and the owner of a signal by its first step.
const oldFrame = (scene: SceneMessage, thing: string) =>
  thing.startsWith("frames.")
    ? scene.frames.find((f) => f.name === thing.slice(7))
    : undefined;
const oldDrives = (signal: string | null, name: string) =>
  signal !== null && signal.split(".")[0] === name;

for (const [name, { scene, craft }] of [
  ["cat_mass", catMass],
  ["minipoc", minipoc],
] as const)
  test(`the craft half gives the links of the old rules for each frame thing and each signal (${name})`, () => {
    const tab = craftScene(scene);
    const frames = Object.entries(craft.things).filter(
      ([, t]) => t.kind === "frame",
    );
    expect(frames.length).toBeGreaterThan(0);
    for (const [id] of frames) {
      expect(frameOfThing(tab, id)).toBe(oldFrame(scene, id));
      const found = oldFrame(scene, id);
      if (found) expect(thingOfFrame(tab, found.name)).toBe(id);
    }
    for (const f of scene.frames)
      expect(thingOfFrame(tab, f.name)).toBe(`frames.${f.name}`);
    const drivers = Object.entries(craft.things).filter(([, t]) =>
      ["servo", "shaft"].includes(t.kind),
    );
    expect(drivers.length).toBeGreaterThan(0);
    for (const [id] of drivers) {
      expect(drivenFrames(tab, id)).toEqual(
        scene.frames.filter((f) => oldDrives(f.signal, id)).map((f) => f.name),
      );
      expect(drivenParts(tab, id)).toEqual(
        scene.parts
          .filter((p) => p.flaps.some((flap) => oldDrives(flap.signal, id)))
          .map((p) => p.name),
      );
      expect(drivenPropellers(tab, id)).toEqual(
        scene.propellers
          .filter((p) => oldDrives(p.signal, id))
          .map((p) => p.name),
      );
    }
    expect(tab.axes).toBe(BODY_AXES);
    expect(tab.mass).toBe(scene.mass);
    expect(tab.offset_m).toEqual([0, 0, 0]);
    // the records of the scene are the records of the message: no copy
    expect(tab.frames).toBe(scene.frames);
    expect(tab.parts).toBe(scene.parts);
    // one scene of the craft for one message
    expect(craftScene(scene)).toBe(tab);
  });

test("the piece half for aft of cat_mass: each item under the id of its thing of the piece, the links from the fields of the messages", () => {
  const { scene, craft } = catMass;
  const tab = sceneOfTab(scene, craft, "aft")!;
  expect(tab.parts.map((p) => p.name).sort()).toEqual([
    "piece.aft.elevator",
    "piece.aft.rudder",
  ]);
  const rudder = tab.parts.find((p) => p.name === "piece.aft.rudder")!;
  // the record of the craft part, with the written frame
  const final = scene.parts.find((p) => p.name === "rudder_stbd")!;
  expect(rudder).toEqual({ ...final, name: "piece.aft.rudder", frame: "rake" });
  expect(rudder.flaps).toBe(final.flaps);
  expect(tab.craftParts.get("piece.aft.rudder")).toEqual({
    name: "rudder_stbd",
    index: scene.parts.indexOf(final),
  });
  // the frames as the server sends them, in the axes of the piece
  expect(tab.frames).toBe(scene.pieces.aft.frames);
  expect(thingOfFrame(tab, "yaw")).toBe("piece.aft.frames.yaw");
  expect(thingOfFrame(tab, "rake")).toBe("piece.aft.frames.rake");
  expect(thingOfFrame(tab, "body")).toBe(undefined);
  expect(frameOfThing(tab, "piece.aft.frames.rake")?.pivot).toEqual(
    scene.pieces.aft.frames[2].pivot,
  );
  expect(drivenFrames(tab, "piece.aft.yaw")).toEqual(["yaw"]);
  expect(drivenFrames(tab, "piece.aft.rake")).toEqual(["rake"]);
  expect(tab.point_masses).toEqual([
    { ...scene.pieces.aft.point_masses[0], name: "piece.aft.rudder_mass" },
  ]);
  // the selection of the frame yaw, or of its servo, marks its own mark and the parts on it
  // and on the frames under it
  for (const thing of ["piece.aft.frames.yaw", "piece.aft.yaw"]) {
    const sets = marked(tab, [thing]);
    expect([...sets.frames]).toEqual(["yaw"]);
    expect([...sets.parts].sort()).toEqual([
      "piece.aft.elevator",
      "piece.aft.rudder",
    ]);
  }
  expect(tab.names.get("piece.aft.rudder")).toBe("rudder");
  expect(tab.names.get("piece.aft.rudder_mass")).toBe("rudder_mass");
  expect(tab.names.get("piece.aft.frames.yaw")).toBe("yaw");
  // no totals; the balls keep the total mass of the craft
  expect(tab.mass).toBe(null);
  expect(tab.scale_kg).toBe(scene.mass.total.mass_kg);
  expect(tab.offset_m).toBe(scene.pieces.aft.offset_m);
  expect(tab.axes).toBe(PIECE_AXES);
  // one scene of the piece for the same messages
  expect(sceneOfTab(scene, structuredClone(craft), "aft")).toBe(tab);
});

test("the scene of a tab: none with no scene, with no craft for a piece, and for a piece that the messages have not", () => {
  const { scene, craft } = catMass;
  expect(sceneOfTab(null, craft, null)).toBe(null);
  expect(sceneOfTab(null, craft, "aft")).toBe(null);
  expect(sceneOfTab(scene, null, "aft")).toBe(null);
  expect(sceneOfTab(scene, craft, "gone")).toBe(null);
  expect(sceneOfTab(scene, { ...craft, pieces: [] }, "aft")).toBe(null);
  expect(sceneOfTab(scene, craft, null)).toBe(craftScene(scene));
});

test("the axes of a tab come from the tab: a piece tab says the axes of the piece also with no scene, and never the words body axes; a piece tab with no scene draws no reference", () => {
  const { scene, craft } = catMass;
  expect(axesOfTab(null)).toBe(BODY_AXES);
  expect(axesOfTab("aft")).toBe(PIECE_AXES);
  expect(sceneOfTab(scene, craft, null)!.axes).toBe(axesOfTab(null));
  expect(sceneOfTab(scene, craft, "aft")!.axes).toBe(axesOfTab("aft"));
  // no scene in the piece tab: the axes are still those of the piece
  expect(sceneOfTab(null, craft, "aft")).toBe(null);
  for (const words of Object.values(axesOfTab("aft")))
    expect(words.toLowerCase()).not.toContain("body axes");
  const references = new Map([["planform", 1]]);
  expect(referencesOfTab("aft", null, references).size).toBe(0);
  const tab = sceneOfTab(scene, craft, "aft");
  expect(referencesOfTab("aft", tab, references)).toBe(references);
  expect(referencesOfTab(null, null, references)).toBe(references);
});

test("the servos of aft drive their frames in both halves (ruling P21: a change of the form of a signal fails here for the craft and for the piece)", () => {
  const { scene, craft } = catMass;
  const craftTab = craftScene(scene);
  const pieceTab = sceneOfTab(scene, craft, "aft")!;
  expect(drivenFrames(craftTab, "yaw_stbd")).toEqual(["yaw_stbd"]);
  expect(drivenFrames(pieceTab, "piece.aft.yaw")).toEqual(["yaw"]);
  expect(drivenFrames(pieceTab, "piece.aft.rake")).toEqual(["rake"]);
  expect([...marked(craftTab, ["rake_stbd"]).parts].sort()).toEqual([
    "elevator_stbd",
    "rudder_stbd",
  ]);
  expect([...marked(pieceTab, ["piece.aft.rake"]).parts].sort()).toEqual([
    "piece.aft.elevator",
    "piece.aft.rudder",
  ]);
});

test("a flap of a part of a piece: its servo of the piece drives it through the link of the craft; its signal has no written name, so its row of Computed is left out", () => {
  const { scene, craft } = catMass;
  const servo = craft.things["rake_stbd"];
  // the rudder gets a flap that the servo rake drives (the signal of the craft)
  const flapped: SceneMessage = {
    ...scene,
    parts: scene.parts.map((p) =>
      p.name === "rudder_stbd"
        ? {
            ...p,
            flaps: [
              {
                signal: "rake_stbd.angle",
                hinge_a: [-0.8, 0.38, 0.1],
                hinge_b: [-0.8, 0.38, 0.3],
                eta: [0.7, 1],
              },
            ],
          }
        : p,
    ),
  };
  expect(servo.in_piece).toBe("piece.aft.rake");
  const tab = sceneOfTab(flapped, craft, "aft")!;
  expect(drivenParts(tab, "piece.aft.rake")).toEqual(["piece.aft.rudder"]);
  const rudder = tab.parts.find((p) => p.name === "piece.aft.rudder")!;
  expect(partFacts(rudder, tab).map((f) => f.name)).toEqual(["kind", "frame"]);
  // a part of a piece with no written frame (an empty frame): no frame row, never a final name
  expect(partFacts({ ...rudder, frame: "" }, tab).map((f) => f.name)).toEqual([
    "kind",
  ]);
  // in the craft the row is there, with the signal
  const craftTab = craftScene(flapped);
  const final = craftTab.parts.find((p) => p.name === "rudder_stbd")!;
  expect(partFacts(final, craftTab).map((f) => f.text)).toContain(
    "rake_stbd.angle, eta 0.7 to 1",
  );
});
