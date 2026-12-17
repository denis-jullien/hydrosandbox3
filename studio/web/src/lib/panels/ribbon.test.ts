import { expect, test } from "vitest";
import { BODY, GROUP, type TreeNode } from "#lib/link/protocol.ts";
import {
  Session,
  type LatticeData,
  type ReferenceData,
} from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { madeReference, madeSolve } from "#lib/testing/made.ts";
import { recorded } from "#lib/testing/record.ts";
import { craftScene, type CraftScene } from "#lib/view/sets.ts";
import {
  actionsOf,
  drawnOf,
  fitTargets,
  followTitle,
  kindWord,
  LAYER_TOOLS,
  toolsOf,
  type Drawn,
  type Held,
} from "./ribbon.ts";
import { subjectOf } from "./shell.ts";
import { findNode, nodeOfSelection, targetOf, type Selected } from "./tree.ts";

/** A session with the messages of the record `name` (no link; no arrays: the rules read only
 *  which messages came). */
function played(name: "small" | "minipoc"): Session {
  const session = new Session();
  for (const { message } of recorded(name)) session.receive(message, {});
  return session;
}

/** The MiniPOC: its craft, its tree and its scene. */
const held = played("minipoc");
const craft = held.craft!;
const tree = held.tree;
const scene = craftScene(held.scene!);

/** What the page draws of the MiniPOC with its mesh: each part has a lattice but the pods;
 *  both references were read. */
const DRAWN: Drawn = {
  lattice: new Set(
    scene.parts.map((p) => p.name).filter((name) => !name.startsWith("pod")),
  ),
  references: new Set(["MINIPOC_2m_cut", "minipoc_surfaces_and_points"]),
};

const NOTHING: Selected = { things: [], inside: null, group: null, gate: null };
const things = (...keys: string[]): Selected => ({ ...NOTHING, things: keys });

/** The tools of `selected` on the MiniPOC. */
const toolsFor = (
  selected: Selected,
  layers = new Layers(),
  drawn = DRAWN,
  shown: CraftScene | null = scene,
  picture: Held = held,
) => toolsOf(selected, picture, shown, layers, drawn);
const fitFor = (
  selected: Selected,
  layers = new Layers(),
  drawn = DRAWN,
  picture: Held = held,
) => fitTargets(selected, picture, scene, layers, drawn);

/** The word of the ribbon for `selected`, from the same row and subject as the panel card. */
function word(selected: Selected, nodes: TreeNode[] = tree) {
  const id = nodeOfSelection(nodes, selected, null);
  const row = id === null ? null : findNode(nodes, id);
  return kindWord(selected, subjectOf(craft, nodes, selected, row), row);
}

/** The tools as `group: id` (`pressed` in brackets for a switch). */
function shown(tools: ReturnType<typeof toolsOf>): string[] {
  return tools.map(
    (t) =>
      `${t.group}: ${t.id}` + (t.pressed === null ? "" : ` [${t.pressed}]`),
  );
}

test("nothing selected: no tool and no word", () => {
  expect(toolsFor(NOTHING)).toEqual([]);
  expect(word(NOTHING)).toBe(null);
  const none = { craft: null, tree: [], solve: null };
  expect(
    toolsOf(things("front_foil"), none, scene, new Layers(), DRAWN),
  ).toEqual([]);
});

test("a part with a loft: the tools of the thing and the switches of its own layers", () => {
  const tools = toolsFor(things("front_foil"));
  expect(shown(tools)).toEqual([
    "Thing: isolate [false]",
    "Thing: fit",
    "Display: loft [true]",
    "Display: lattice [false]",
    "Display: outlines [true]",
    "Display: hinges [false]",
  ]);
  expect(tools.map((t) => t.label)).toEqual([
    "Isolate",
    "Fit",
    "Loft",
    "Lattice",
    "Outlines",
    "Hinges",
  ]);
  expect(word(things("front_foil"))).toBe("FOIL");
});

test("a part with no flap has no switch of the hinge lines: it draws nothing", () => {
  const tools = toolsFor(things("rudder_port"));
  expect(shown(tools)).toEqual([
    "Thing: isolate [false]",
    "Thing: fit",
    "Display: loft [true]",
    "Display: lattice [false]",
    "Display: outlines [true]",
  ]);
  expect(word(things("rudder_port"))).toBe("STRUT");
});

test("the switch of the lattice follows the layer of the part, not the layer of all", () => {
  const layers = new Layers();
  const lattice = () =>
    toolsFor(things("rudder_port"), layers).find((t) => t.id === "lattice")!;
  expect(lattice().pressed).toBe(false);
  layers.set("lattice", true, "rudder_port");
  expect(lattice().pressed).toBe(true);
  expect(lattice().title).toBe("Lattice of rudder_port");
  layers.set("lattice", false, "rudder_port");
  layers.set("lattice", true); // all parts: the part keeps its own value
  expect(lattice().pressed).toBe(false);
});

test("a part whose lattice has not come has no switch of the lattice", () => {
  const none: Drawn = { ...DRAWN, lattice: new Set() };
  expect(
    toolsFor(things("rudder_port"), new Layers(), none).map((t) => t.id),
  ).not.toContain("lattice");
});

test("Isolate is pressed when the selected things are the isolated ones", () => {
  const layers = new Layers();
  const isolate = (keys: string[]) =>
    toolsFor(things(...keys), layers).find((t) => t.id === "isolate")!;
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

test("with two things selected the titles of Isolate and Fit name the selection, not one of the things", () => {
  const tools = toolsFor(things("rudder_stbd", "rudder_port"));
  const title = (id: string) => tools.find((t) => t.id === id)!.title;
  expect(title("isolate")).toBe(
    "Isolate: hide the parts other than the selected things",
  );
  expect(title("fit")).toBe("Fit: show all of the selection");
  // one thing: the label of the thing
  expect(
    toolsFor(things("references.MINIPOC_2m_cut")).find(
      (t) => t.id === "isolate",
    )!.title,
  ).toBe("Isolate: hide the parts other than MINIPOC_2m_cut");
});

test("a reference: Isolate, Fit; no switch of a layer", () => {
  const selected = things("references.MINIPOC_2m_cut");
  expect(shown(toolsFor(selected))).toEqual([
    "Thing: isolate [false]",
    "Thing: fit",
  ]);
  expect(word(selected)).toBe("REFERENCE");
});

test("a frame: Fit (to its pivot)", () => {
  const selected = things("frames.rake_port");
  expect(shown(toolsFor(selected))).toEqual(["Thing: fit"]);
  expect(word(selected)).toBe("JOINT");
});

test("a thing with nothing drawn (an actuator, a source file, the settings) has no Fit: it would do nothing", () => {
  expect(shown(toolsFor(things("actuators.rake_port")))).toEqual([]);
  expect(word(things("actuators.rake_port"))).toBe("ACTUATOR");
  expect(shown(toolsFor(things("files.assets/front_251017_v4.foil")))).toEqual(
    [],
  );
  expect(word(things("files.assets/front_251017_v4.foil"))).toBe("FOIL FILE");
  expect(shown(toolsFor(things("solve")))).toEqual([]);
});

test("a flap: the word is the kind of its row", () => {
  expect(word(things("flaps.flap_port"))).toBe("FLAP");
});

test("the word of a kind with `_` has a space: a point mass is POINT MASS; the body, a radar and a propeller", () => {
  const small = played("small");
  const selected = things("ballast");
  const id = nodeOfSelection(small.tree, selected, null);
  const row = id === null ? null : findNode(small.tree, id);
  expect(
    kindWord(selected, subjectOf(small.craft, small.tree, selected, row), row),
  ).toBe("POINT MASS");
  expect(word(things(BODY))).toBe("BODY");
  expect(word(things("radar_port"))).toBe("RADAR");
  expect(word(things("prop_port"))).toBe("PROPELLER");
});

test("a group: Fit, which fits the drawn things of its rows; its label is the word", () => {
  const foils = { ...NOTHING, group: "foils" };
  expect(shown(toolsFor(foils))).toEqual(["Thing: fit"]);
  expect(word(foils)).toBe("FOILS");
  // a flap row is not a drawn thing
  expect(fitFor(foils)).toEqual([
    "front_foil",
    "elevator_stbd",
    "elevator_port",
  ]);
  expect(fitFor({ ...NOTHING, group: "struts" })).toEqual([
    "front_strut_port",
    "front_strut_stbd",
    "rudder_stbd",
    "rudder_port",
  ]);
  expect(fitFor({ ...NOTHING, group: "joints" })).toEqual([
    "frames.yaw_stbd",
    "frames.rake_stbd",
    "frames.yaw_port",
    "frames.rake_port",
  ]);
  // a group with nothing drawn has no tool
  const actuators = { ...NOTHING, group: "actuators" };
  expect(toolsFor(actuators)).toEqual([]);
  expect(word(actuators)).toBe("ACTUATORS");
  // a group with no row has no word (not its raw key)
  expect(word({ ...NOTHING, group: "no_such_group" })).toBe(null);
});

test("Fit does not count a thing that an eye of SOURCES hides, also a selected one", () => {
  const layers = new Layers();
  layers.takeShows(tree);
  layers.eye("files/assets/aft_251017_v5_5cm.foil", false);
  layers.eye("files/assets/MINIPOC_2m_cut.stl", false);
  expect(fitFor({ ...NOTHING, group: "foils" }, layers)).toEqual([
    "front_foil",
  ]);
  expect(fitFor(things("rudder_port", "front_foil"), layers)).toEqual([
    "front_foil",
  ]);
  expect(fitFor(things("references.MINIPOC_2m_cut"), layers)).toEqual([]);
  expect(shown(toolsFor(things("rudder_port"), layers))).not.toContain(
    "Thing: fit",
  );
});

test("a gate: Fit, which fits the parts that the gate checks; the word is GATE", () => {
  const gate = { ...NOTHING, gate: "ring_aspect" };
  const check = (thing: string) => ({
    name: "ring_aspect",
    state: "good" as const,
    mark: "checked" as const,
    value: 1,
    limit: null,
    thing,
    message: null,
  });
  const picture = {
    ...held,
    craft,
    tree,
    solve: madeSolve([check("front_foil"), check("rudder_port")]),
  };
  expect(shown(toolsFor(gate, new Layers(), DRAWN, scene, picture))).toEqual([
    "Thing: fit",
  ]);
  expect(fitFor(gate, new Layers(), DRAWN, picture)).toEqual([
    "front_foil",
    "rudder_port",
  ]);
  // before the checks come there is nothing to fit
  expect(fitFor(gate, new Layers(), DRAWN, { ...held, solve: null })).toEqual(
    [],
  );
});

test("with no scene a part has no loft: no tool", () => {
  expect(
    shown(toolsFor(things("rudder_port"), new Layers(), DRAWN, null)),
  ).toEqual([]);
  // a reference that was read is drawn from its own message, not from the scene
  expect(
    shown(
      toolsFor(things("references.MINIPOC_2m_cut"), new Layers(), DRAWN, null),
    ),
  ).toEqual(["Thing: isolate [false]", "Thing: fit"]);
});

test("a pod has no lattice: its switches are the loft and the outlines only", () => {
  expect(shown(toolsFor(things("pod_port")))).toEqual([
    "Thing: isolate [false]",
    "Thing: fit",
    "Display: loft [true]",
    "Display: outlines [true]",
  ]);
  expect(toolsFor(things("elevator_port")).map((t) => t.id)).toContain(
    "lattice",
  );
});

test("a reference with an error, or not read yet, has nothing drawn: no tool", () => {
  const read: Drawn = {
    ...DRAWN,
    references: new Set(["minipoc_surfaces_and_points"]),
  };
  const cut = things("references.MINIPOC_2m_cut");
  expect(shown(toolsFor(cut, new Layers(), read))).toEqual([]);
  expect(fitFor(cut, new Layers(), read)).toEqual([]);
  // a selected reference that was read is drawn also when its layer is off
  const layers = new Layers();
  layers.references.minipoc_surfaces_and_points = {
    visible: false,
    groups: {},
  };
  expect(
    shown(
      toolsFor(things("references.minipoc_surfaces_and_points"), layers, read),
    ),
  ).toEqual(["Thing: isolate [false]", "Thing: fit"]);
});

test("As all shows when the part has layers of its own, after the switches", () => {
  const layers = new Layers();
  expect(
    toolsFor(things("rudder_port"), layers).map((t) => t.id),
  ).not.toContain("as_all");
  layers.set("lattice", true, "rudder_port");
  const tools = toolsFor(things("rudder_port"), layers);
  expect(tools.at(-1)).toEqual({
    id: "as_all",
    label: "As all",
    icon: "layers",
    group: "Display",
    pressed: null,
    title: "Use the layers of all parts for this part",
  });
  // another part has no value of its own
  expect(
    toolsFor(things("rudder_stbd"), layers).map((t) => t.id),
  ).not.toContain("as_all");
  // its action clears the values of the part: the part follows all parts again
  const actions = actionsOf({
    layers,
    things: () => ["rudder_port"],
    fit: () => {},
  });
  actions.as_all(tools.at(-1)!);
  expect(layers.ofPart("rudder_port")).toEqual({});
  expect(
    toolsFor(things("rudder_port"), layers).map((t) => t.id),
  ).not.toContain("as_all");
});

test("the actions of the switches: a layer of the part, isolate and show all", () => {
  const layers = new Layers();
  const actions = actionsOf({
    layers,
    things: () => ["rudder_port"],
    fit: () => {},
  });
  const tool = (id: string) =>
    toolsFor(things("rudder_port"), layers).find((t) => t.id === id)!;
  actions.lattice(tool("lattice"));
  expect(layers.visibleOf("lattice", "rudder_port")).toBe(true);
  expect(layers.visibleOf("lattice")).toBe(false);
  actions.isolate(tool("isolate"));
  expect(layers.isolated).toEqual(["rudder_port"]);
  actions.isolate(tool("isolate"));
  expect(layers.isolated).toBe(null);
});

test("what the page draws: the parts whose lattice came, the references that were read", () => {
  const corners = { lattice_corners: new Float32Array(12) };
  const lattices = new Map<string, LatticeData>([
    ["front_foil", { digest: "a", arrays: corners }],
    ["no_such_part", { digest: "b", arrays: corners }],
  ]);
  const read = madeReference("hull");
  const references = new Map<string, ReferenceData>([
    [
      "hull",
      {
        message: read.message as ReferenceData["message"],
        arrays: {
          points: new Float32Array(read.frames[0]),
          triangles: new Uint32Array(read.frames[1]),
        },
        current: true,
      },
    ],
    [
      "cut",
      {
        message: {
          type: "reference",
          t_s: 0,
          name: "cut",
          file: "cut.stl",
          error: { kind: "Stopped", message: "the job was stopped" },
        },
        arrays: null,
        current: true,
      },
    ],
  ]);
  expect(drawnOf(scene, lattices, references)).toEqual({
    lattice: new Set(["front_foil"]),
    references: new Set(["hull"]),
  });
  expect(drawnOf(null, new Map(), new Map())).toEqual({
    lattice: new Set(),
    references: new Set(),
  });
});

test("each tool that the ribbon can show has an action", () => {
  const actions = actionsOf({
    layers: new Layers(),
    things: () => [],
    fit: () => {},
  });
  const small = played("small");
  const ids = new Set<string>();
  for (const { picture, shownScene } of [
    { picture: held, shownScene: scene },
    { picture: small, shownScene: craftScene(small.scene!) },
  ]) {
    const walk = (nodes: readonly TreeNode[]) => {
      for (const node of nodes) {
        const target = targetOf(node);
        if (target !== null) {
          const selected: Selected =
            "gate" in target
              ? { ...NOTHING, gate: target.gate }
              : "group" in target
                ? { ...NOTHING, group: target.group, inside: target.inside }
                : { ...NOTHING, things: target.things, inside: target.inside };
          // the layers of now, and the layers with the selection isolated and with values
          // of its own
          const own = new Layers();
          own.isolate(selected.things);
          for (const thing of selected.things) own.set("hinges", true, thing);
          for (const layers of [new Layers(), own])
            for (const tool of toolsOf(
              selected,
              picture,
              shownScene,
              layers,
              DRAWN,
            ))
              ids.add(tool.id);
        }
        walk(node.children);
      }
    };
    walk(picture.tree);
  }
  expect([...ids].sort()).toEqual(
    [
      "as_all",
      "fit",
      "hinges",
      "isolate",
      "lattice",
      "loft",
      "outlines",
    ].sort(),
  );
  for (const id of ids) expect(actions[id], id).toBeTypeOf("function");
});

test("each tool id is one time in the list", () => {
  for (const selected of [
    things("front_foil"),
    things("references.MINIPOC_2m_cut"),
    { ...NOTHING, group: "foils" },
  ]) {
    const ids = toolsFor(selected).map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
  }
});

test("the body, a radar and a propeller: Fit when their mark is drawn; no Isolate", () => {
  const tools = (selected: Selected, layers = new Layers()) =>
    shown(toolsFor(selected, layers));
  const fit = (selected: Selected, layers = new Layers()) =>
    fitFor(selected, layers);
  // a selected thing always shows its mark: Fit
  for (const key of [BODY, "radar_port", "prop_stbd"])
    expect(tools(things(key))).toEqual(["Thing: fit"]);
  // with no scene nothing is drawn: no Fit
  expect(shown(toolsFor(things(BODY), new Layers(), DRAWN, null))).toEqual([]);
  // the group Mass draws each mass mark; the group Sensors only with the layer on
  expect(fit({ ...NOTHING, group: GROUP.mass })).toEqual([BODY]);
  const sensors = { ...NOTHING, group: "sensors" };
  expect(fit(sensors)).toEqual([]);
  expect(tools(sensors)).toEqual([]);
  const layers = new Layers();
  layers.set("mass", true);
  expect(fit(sensors, layers)).toEqual(["radar_stbd", "radar_port"]);
  expect(fit({ ...NOTHING, group: "propulsion" }, layers)).toEqual([
    "prop_stbd",
    "prop_port",
  ]);
});

test("no selection has a tool of the code: each thing of the craft and a group have only Isolate, Fit, the layers and As all", () => {
  const known = [
    "isolate",
    "fit",
    "as_all",
    ...LAYER_TOOLS.map(({ layer }) => layer),
  ];
  const selections: Selected[] = [
    ...Object.keys(craft.things).map((key) => things(key)),
    { ...NOTHING, group: "foils" },
  ];
  for (const selected of selections)
    for (const tool of toolsFor(selected)) expect(known).toContain(tool.id);
});

test("the title of the switch Editor says whether a click on a thing shows its line in the editor", () => {
  expect(followTitle(true)).toBe(
    "Follow in the editor: on. A click on a thing shows its line in the editor",
  );
  expect(followTitle(false)).toBe("Follow in the editor: off");
});

test("the row Plant of LIVE while the view draws a live pose: the switch Water plane, on at the start; its action turns the layer water; with no pose drawn, no switch (it would do nothing)", () => {
  const layers = new Layers();
  const plant = things("live.plant");
  const tools = toolsOf(plant, held, scene, layers, DRAWN, true);
  expect(shown(tools)).toEqual(["Display: water [true]"]);
  expect(tools[0].label).toBe("Water plane");
  expect(tools[0].title).toBe("Water plane: the calm-water plane of the plant");
  const actions = actionsOf({ layers, things: () => [], fit: () => {} });
  actions.water(tools[0]);
  expect(layers.visibleOf("water")).toBe(false);
  expect(shown(toolsOf(plant, held, scene, layers, DRAWN, true))).toEqual([
    "Display: water [false]",
  ]);
  expect(toolsOf(plant, held, scene, layers, DRAWN, false)).toEqual([]);
  expect(toolsOf(plant, held, scene, layers, DRAWN)).toEqual([]);
  // another row of LIVE and a part: no switch of the water
  expect(
    shown(
      toolsOf(
        things("live.diagnostics.hs_plant: timing"),
        held,
        scene,
        layers,
        DRAWN,
        true,
      ),
    ),
  ).toEqual([]);
  expect(
    shown(toolsOf(things("front_foil"), held, scene, layers, DRAWN, true)),
  ).not.toContain("Display: water [false]");
});
