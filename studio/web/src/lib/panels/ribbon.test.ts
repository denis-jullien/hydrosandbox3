import { expect, test } from "vitest";
import type {
  Flap,
  SceneFrame,
  SceneMessage,
  ScenePart,
} from "#lib/link/protocol.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { fitTargets, kindWord, toolsOf } from "./ribbon.ts";

/** The MiniPOC after its measures. The record has no scene message. */
const craft = recordedCraft("minipoc").craft;

const FLAP: Flap = {
  signal: "flap_port.angle",
  hinge_a: [0, 0, 0],
  hinge_b: [0, 1, 0],
  eta: [0, 1],
};
const part = (name: string, flaps: Flap[] = []): ScenePart => ({
  name,
  kind: "foil",
  frame: "body",
  hash: "",
  end_faces: [],
  flaps,
});
const frame = (name: string): SceneFrame => ({
  name,
  parent: null,
  kind: "revolute",
  pivot: [0, 0, 0],
  axis: [0, 1, 0],
  limits_rad: null,
  signal: null,
});
/** A scene of the MiniPOC: each part with a loft (the pods too), the front foil with its two
 *  flaps, and the four frames of the joints. */
const scene: SceneMessage = {
  type: "scene",
  t_s: 0,
  generation: 1,
  plan_is_display: false,
  frames: [
    "aft_yaw_stbd",
    "aft_rake_stbd",
    "aft_yaw_port",
    "aft_rake_port",
  ].map(frame),
  propellers: [],
  parts: [
    part("front_foil", [FLAP, FLAP]),
    ...[
      "pod_port",
      "pod_stbd",
      "front_strut_stbd",
      "front_strut_port",
      "rudder_stbd",
      "elevator_stbd",
      "rudder_port",
      "elevator_port",
    ].map((name) => part(name)),
  ],
};

const NOTHING = { things: [], inside: null, group: null, gate: null };
const things = (...keys: string[]) => ({ ...NOTHING, things: keys });

/** The tools as `group: id` (`pressed` in brackets for a switch). */
function shown(tools: ReturnType<typeof toolsOf>): string[] {
  return tools.map(
    (t) =>
      `${t.group}: ${t.id}` + (t.pressed === null ? "" : ` [${t.pressed}]`),
  );
}

test("nothing selected: no tool and no word", () => {
  expect(toolsOf(NOTHING, craft, scene, new Layers())).toEqual([]);
  expect(kindWord(NOTHING, craft)).toBe(null);
  expect(toolsOf(things("front_foil"), null, scene, new Layers())).toEqual([]);
});

test("a part with a loft: the tools of the thing and the switches of its own layers", () => {
  const tools = toolsOf(things("front_foil"), craft, scene, new Layers());
  expect(shown(tools)).toEqual([
    "Thing: show_text",
    "Thing: isolate [false]",
    "Thing: fit",
    "Display: loft [true]",
    "Display: lattice [false]",
    "Display: outlines [true]",
    "Display: hinges [false]",
  ]);
  expect(tools.map((t) => t.label)).toEqual([
    "Show text",
    "Isolate",
    "Fit",
    "Loft",
    "Lattice",
    "Outlines",
    "Hinges",
  ]);
  expect(kindWord(things("front_foil"), craft)).toBe("FOIL");
});

test("a part with no flap has no switch of the hinge lines: it draws nothing", () => {
  const tools = toolsOf(things("rudder_port"), craft, scene, new Layers());
  expect(shown(tools)).toEqual([
    "Thing: show_text",
    "Thing: isolate [false]",
    "Thing: fit",
    "Display: loft [true]",
    "Display: lattice [false]",
    "Display: outlines [true]",
  ]);
  expect(kindWord(things("rudder_port"), craft)).toBe("STRUT");
});

test("the switch of the lattice follows the layer of the part, not the layer of all", () => {
  const layers = new Layers();
  const lattice = () =>
    toolsOf(things("rudder_port"), craft, scene, layers).find(
      (t) => t.id === "lattice",
    )!;
  expect(lattice().pressed).toBe(false);
  layers.set("lattice", true, "rudder_port");
  expect(lattice().pressed).toBe(true);
  expect(lattice().title).toBe("Lattice of rudder_port");
  layers.set("lattice", false, "rudder_port");
  layers.set("lattice", true); // all parts: the part keeps its own value
  expect(lattice().pressed).toBe(false);
});

test("Isolate is pressed when the selected things are the isolated ones", () => {
  const layers = new Layers();
  const isolate = (keys: string[]) =>
    toolsOf(things(...keys), craft, scene, layers).find(
      (t) => t.id === "isolate",
    )!;
  expect(isolate(["rudder_port"]).pressed).toBe(false);
  layers.isolate(["rudder_port"]);
  expect(isolate(["rudder_port"]).pressed).toBe(true);
  // another selection: the switch is off, a click isolates it
  expect(isolate(["front_foil"]).pressed).toBe(false);
  layers.isolate(["rudder_port", "front_foil"]);
  expect(isolate(["front_foil", "rudder_port"]).pressed).toBe(true);
  expect(isolate(["front_foil"]).pressed).toBe(false);
  layers.showAll();
  expect(isolate(["front_foil", "rudder_port"]).pressed).toBe(false);
});

test("the title of Show text has the key of the text card", () => {
  const tools = toolsOf(things("rudder_port"), craft, scene, new Layers());
  expect(tools.find((t) => t.id === "show_text")!.title).toBe("Show text (F8)");
  expect(tools.find((t) => t.id === "fit")!.title).toBe(
    "Fit: show all of rudder_port",
  );
});

test("a reference: Show text, Isolate, Fit; no switch of a layer", () => {
  const selected = things("references.hull");
  expect(shown(toolsOf(selected, craft, scene, new Layers()))).toEqual([
    "Thing: show_text",
    "Thing: isolate [false]",
    "Thing: fit",
  ]);
  expect(kindWord(selected, craft)).toBe("REFERENCE");
});

test("a frame: Show text and Fit (to its pivot)", () => {
  const selected = things("frames.aft_rake_port");
  expect(shown(toolsOf(selected, craft, scene, new Layers()))).toEqual([
    "Thing: show_text",
    "Thing: fit",
  ]);
  expect(kindWord(selected, craft)).toBe("JOINT");
});

test("a thing with nothing drawn (a servo) has no Fit: it would do nothing", () => {
  const selected = things("rake_port");
  expect(shown(toolsOf(selected, craft, scene, new Layers()))).toEqual([
    "Thing: show_text",
  ]);
  expect(kindWord(selected, craft)).toBe("SERVO");
});

test("a flap: the word is the kind of its row", () => {
  expect(
    kindWord({ ...things("front_foil"), inside: "flaps.port_half" }, craft),
  ).toBe("FLAP");
});

test("a group: Fit, which fits the drawn things of its rows; its label is the word", () => {
  const parts = { ...NOTHING, group: "parts" };
  expect(shown(toolsOf(parts, craft, scene, new Layers()))).toEqual([
    "Thing: fit",
  ]);
  expect(kindWord(parts, craft)).toBe("PARTS");
  expect(fitTargets(parts, craft, scene)).toEqual([
    "front_foil",
    "pod_port",
    "pod_stbd",
    "front_strut_stbd",
    "front_strut_port",
    "rudder_stbd",
    "elevator_stbd",
    "rudder_port",
    "elevator_port",
  ]);
  const joints = { ...NOTHING, group: "joints" };
  expect(fitTargets(joints, craft, scene)).toEqual([
    "frames.aft_yaw_stbd",
    "frames.aft_rake_stbd",
    "frames.aft_yaw_port",
    "frames.aft_rake_port",
  ]);
  // a group with nothing drawn has no tool
  const values = { ...NOTHING, group: "values" };
  expect(toolsOf(values, craft, scene, new Layers())).toEqual([]);
  expect(kindWord(values, craft)).toBe("VALUES");
  // a value inside the group: the kind of its row
  expect(kindWord({ ...values, inside: "x_ref_lcb_m" }, craft)).toBe("VALUE");
  expect(
    toolsOf({ ...NOTHING, group: "servos" }, craft, scene, new Layers()),
  ).toEqual([]);
});

test("a gate: Fit, which fits the parts that the gate checks; the word is GATE", () => {
  const gate = { ...NOTHING, gate: "ring_aspect" };
  expect(shown(toolsOf(gate, craft, scene, new Layers()))).toEqual([
    "Thing: fit",
  ]);
  expect(kindWord(gate, craft)).toBe("GATE");
  expect(fitTargets(gate, craft, scene)).toEqual([
    "front_foil",
    "front_strut_stbd",
    "front_strut_port",
    "rudder_stbd",
    "elevator_stbd",
    "rudder_port",
    "elevator_port",
  ]);
});

test("with no scene a part has no loft: Show text only", () => {
  expect(
    shown(toolsOf(things("rudder_port"), craft, null, new Layers())),
  ).toEqual(["Thing: show_text"]);
  // a reference is drawn from its own message, not from the scene
  expect(
    shown(toolsOf(things("references.hull"), craft, null, new Layers())),
  ).toEqual(["Thing: show_text", "Thing: isolate [false]", "Thing: fit"]);
});

test("each tool id is one time in the list", () => {
  for (const selected of [
    things("front_foil"),
    things("references.hull"),
    { ...NOTHING, group: "parts" },
  ]) {
    const ids = toolsOf(selected, craft, scene, new Layers()).map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
  }
});
