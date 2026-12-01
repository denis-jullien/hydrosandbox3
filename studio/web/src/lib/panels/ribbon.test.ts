import { expect, test } from "vitest";
import {
  BODY,
  GROUP,
  type Arrays,
  type CraftMessage,
  type Flap,
  type Matrix3,
  type SceneFrame,
  type SceneMessage,
  type ScenePart,
  type TreeNode,
  type Vector3,
} from "#lib/link/protocol.ts";
import { Session, type ReferenceData } from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { minipocScene, recordedCraft } from "#lib/testing/crafts.ts";
import { recorded, recordedScene } from "#lib/testing/record.ts";
import {
  actionsOf,
  CRAFT_TOOLS,
  drawnOf,
  fitTargets,
  kindWord,
  toolsOf,
  type Drawn,
} from "./ribbon.ts";
import { subjectOf } from "./shell.ts";
import { finalOf, pieceCraft } from "./tabs.ts";
import { tabOf } from "#lib/testing/drawn.ts";
import { craftScene, sceneOfTab, type TabScene } from "#lib/view/tab_scene.ts";
import { findNode, nodeOfSelection, targetOf, type Selected } from "./tree.ts";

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
const IDENTITY: Matrix3 = [
  [1, 0, 0],
  [0, 1, 0],
  [0, 0, 1],
];
/** A mass of 1 kg at the origin; the ribbon does not read it. */
const MASS = {
  mass_kg: 1,
  cg_m: [0, 0, 0] as Vector3,
  inertia_cg_kgm2: IDENTITY,
};
/** A scene of the MiniPOC: each part with a loft (the pods too), the front foil with its two
 *  flaps, and the four frames of the joints. */
const message: SceneMessage = {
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
  mass: {
    body: MASS,
    total: { ...MASS, axes: IDENTITY, gyration_m: [1, 1, 1] },
  },
  point_masses: [],
  radars: [],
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
  pieces: {}, // the ribbon does not read the pieces
};
const scene = craftScene(message);

/** What the page draws of the MiniPOC: each part has a lattice but the pods (no
 *  `lattice_corners`); both references were read. */
const DRAWN: Drawn = {
  lattice: new Set(
    scene.parts.map((p) => p.name).filter((name) => !name.startsWith("pod")),
  ),
  references: new Set(["hull", "lifting_surfaces"]),
};

const NOTHING: Selected = { things: [], inside: null, group: null, gate: null };
const things = (...keys: string[]): Selected => ({ ...NOTHING, things: keys });

/** The tools of `selected` on the MiniPOC. */
const toolsFor = (
  selected: Selected,
  layers = new Layers(),
  drawn = DRAWN,
  shown: TabScene | null = scene,
) => toolsOf(selected, craft, shown, layers, drawn);
const fitFor = (selected: Selected, layers = new Layers(), drawn = DRAWN) =>
  fitTargets(selected, craft, scene, layers, drawn);

/** The word of the ribbon for `selected`, from the same row and subject as the panel card. */
function word(selected: Selected, tree: TreeNode[] = craft.tree) {
  const id = nodeOfSelection(tree, selected, null);
  const row = id === null ? null : findNode(tree, id);
  return kindWord(selected, subjectOf(craft, selected, row), row);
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
  expect(
    toolsOf(things("front_foil"), null, scene, new Layers(), DRAWN),
  ).toEqual([]);
});

test("a part with a loft: the tools of the thing and the switches of its own layers", () => {
  const tools = toolsFor(things("front_foil"));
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
  expect(word(things("front_foil"))).toBe("FOIL");
});

test("a part with no flap has no switch of the hinge lines: it draws nothing", () => {
  const tools = toolsFor(things("rudder_port"));
  expect(shown(tools)).toEqual([
    "Thing: show_text",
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

test("the title of Show text has the key of the text card", () => {
  const tools = toolsFor(things("rudder_port"));
  expect(tools.find((t) => t.id === "show_text")!.title).toBe("Show text (F8)");
  expect(tools.find((t) => t.id === "fit")!.title).toBe(
    "Fit: show all of rudder_port",
  );
});

test("with two things selected the titles of Isolate and Fit name the selection, not one of the things", () => {
  const tools = toolsFor(things("rudder_stbd", "rudder_port"));
  const title = (id: string) => tools.find((t) => t.id === id)!.title;
  expect(title("isolate")).toBe(
    "Isolate: hide the parts other than the selected things",
  );
  expect(title("fit")).toBe("Fit: show all of the selection");
  // one thing: its name
  expect(
    toolsFor(things("rudder_port")).find((t) => t.id === "isolate")!.title,
  ).toBe("Isolate: hide the parts other than rudder_port");
});

test("a reference: Show text, Isolate, Fit; no switch of a layer", () => {
  const selected = things("references.hull");
  expect(shown(toolsFor(selected))).toEqual([
    "Thing: show_text",
    "Thing: isolate [false]",
    "Thing: fit",
  ]);
  expect(word(selected)).toBe("REFERENCE");
});

test("a frame: Show text and Fit (to its pivot)", () => {
  const selected = things("frames.aft_rake_port");
  expect(shown(toolsFor(selected))).toEqual(["Thing: show_text", "Thing: fit"]);
  expect(word(selected)).toBe("JOINT");
});

test("a thing with nothing drawn (a servo) has no Fit: it would do nothing", () => {
  const selected = things("rake_port");
  expect(shown(toolsFor(selected))).toEqual(["Thing: show_text"]);
  expect(word(selected)).toBe("SERVO");
});

test("a flap: the word is the kind of its row", () => {
  expect(word({ ...things("front_foil"), inside: "flaps.port_half" })).toBe(
    "FLAP",
  );
});

test("the word of a kind with `_` has a space: a point mass is POINT MASS; the body, a radar, a propeller and a shaft", () => {
  const massCraft = recordedCraft("cat_mass").craft;
  const id = nodeOfSelection(massCraft.tree, things("rudder_mass_port"), null);
  const row = id === null ? null : findNode(massCraft.tree, id);
  const selected = things("rudder_mass_port");
  expect(kindWord(selected, subjectOf(massCraft, selected, row), row)).toBe(
    "POINT MASS",
  );
  expect(word(things(BODY))).toBe("BODY");
  expect(word(things("radar_port"))).toBe("RADAR");
  expect(word(things("prop_port"))).toBe("PROPELLER");
  expect(word(things("shaft_port"))).toBe("SHAFT");
});

test("a group: Fit, which fits the drawn things of its rows; its label is the word", () => {
  const parts = { ...NOTHING, group: "parts" };
  expect(shown(toolsFor(parts))).toEqual(["Thing: fit"]);
  expect(word(parts)).toBe("PARTS");
  expect(fitFor(parts)).toEqual([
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
  expect(fitFor(joints)).toEqual([
    "frames.aft_yaw_stbd",
    "frames.aft_rake_stbd",
    "frames.aft_yaw_port",
    "frames.aft_rake_port",
  ]);
  // a group with nothing drawn has no tool
  const values = { ...NOTHING, group: "values" };
  expect(toolsFor(values)).toEqual([]);
  expect(word(values)).toBe("VALUES");
  // a value inside the group: the kind of its row
  expect(word({ ...values, inside: "x_ref_lcb_m" })).toBe("VALUE");
  expect(toolsFor({ ...NOTHING, group: "servos" })).toEqual([]);
  // a group with no row has no word (not its raw key)
  expect(word({ ...NOTHING, group: "no_such_group" })).toBe(null);
});

test("a gate: Fit, which fits the parts that the gate checks; the word is GATE", () => {
  const gate = { ...NOTHING, gate: "ring_aspect" };
  expect(shown(toolsFor(gate))).toEqual(["Thing: fit"]);
  expect(word(gate)).toBe("GATE");
  expect(fitFor(gate)).toEqual([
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
    shown(toolsFor(things("rudder_port"), new Layers(), DRAWN, null)),
  ).toEqual(["Thing: show_text"]);
  // a reference that was read is drawn from its own message, not from the scene
  expect(
    shown(toolsFor(things("references.hull"), new Layers(), DRAWN, null)),
  ).toEqual(["Thing: show_text", "Thing: isolate [false]", "Thing: fit"]);
});

test("a pod has no lattice: its switches are the loft and the outlines only", () => {
  expect(shown(toolsFor(things("pod_port")))).toEqual([
    "Thing: show_text",
    "Thing: isolate [false]",
    "Thing: fit",
    "Display: loft [true]",
    "Display: outlines [true]",
  ]);
  expect(toolsFor(things("elevator_port")).map((t) => t.id)).toContain(
    "lattice",
  );
});

test("a reference with an error, or not read yet, has nothing drawn: Show text only", () => {
  const read: Drawn = { ...DRAWN, references: new Set(["lifting_surfaces"]) };
  expect(
    shown(toolsFor(things("references.hull"), new Layers(), read)),
  ).toEqual(["Thing: show_text"]);
  expect(fitFor(things("references.hull"), new Layers(), read)).toEqual([]);
  // a selected reference that was read is drawn also when its layer is off
  const layers = new Layers();
  layers.references.lifting_surfaces = { visible: false, groups: {} };
  expect(
    shown(toolsFor(things("references.lifting_surfaces"), layers, read)),
  ).toEqual(["Thing: show_text", "Thing: isolate [false]", "Thing: fit"]);
});

test("the group References: Fit when the layers draw one of its references", () => {
  const references = { ...NOTHING, group: "references" };
  const layers = new Layers();
  layers.references.hull = { visible: true, groups: {} };
  layers.references.lifting_surfaces = { visible: true, groups: {} };
  expect(fitFor(references, layers)).toEqual([
    "references.lifting_surfaces",
    "references.hull",
  ]);
  layers.setReference("hull", false);
  expect(fitFor(references, layers)).toEqual(["references.lifting_surfaces"]);
  layers.setReference("lifting_surfaces", false);
  expect(toolsFor(references, layers)).toEqual([]);
  // a reference with an error is not drawn, also when its layer is on
  layers.setReference("hull", true);
  const read: Drawn = { ...DRAWN, references: new Set() };
  expect(toolsFor(references, layers, read)).toEqual([]);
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
    showText: () => {},
    fit: () => {},
    openInTab: () => {},
    showInCraft: () => {},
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
    showText: () => {},
    fit: () => {},
    openInTab: () => {},
    showInCraft: () => {},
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

/** A session with the recorded messages of the catamaran (no link), each with the names of
 *  its arrays (the bytes are not typed: the rules read only which arrays came). */
function played(): Session {
  const session = new Session();
  for (const { message, frames } of recorded()) {
    const entries = "arrays" in message ? message.arrays : [];
    const arrays = Object.fromEntries(
      entries.map((entry, k) => [entry.name, frames[k]]),
    );
    session.receive(message, arrays as unknown as Arrays);
  }
  return session;
}

test("what the page draws: the parts with a lattice, the references that were read", () => {
  const session = played();
  const drawn = drawnOf(
    tabOf(session.scene),
    session.parts,
    session.references,
  );
  expect([...drawn.lattice].sort()).toEqual([...session.parts.keys()].sort());
  expect([...drawn.references]).toEqual(["planform"]);
  // a pod has no `lattice_corners`; a reference with an error has no arrays
  const pod = session.parts.get("rudder_port")!;
  const { lattice_corners: _, ...arrays } = pod.arrays;
  const failed: ReferenceData = {
    message: {
      type: "reference",
      t_s: 0,
      name: "hull",
      file: "hull.3dm",
      error: {
        kind: null,
        message: "no file",
        file: null,
        line: null,
        column: null,
      },
      marks: {},
    },
    arrays: null,
    current: true,
  };
  const other = drawnOf(
    scene,
    new Map([["pod_port", { ...pod, arrays }]]),
    new Map([["hull", failed]]),
  );
  expect(other).toEqual({ lattice: new Set(), references: new Set() });
});

test("each tool that the ribbon can show has an action", () => {
  const actions = actionsOf({
    layers: new Layers(),
    things: () => [],
    showText: () => {},
    fit: () => {},
    openInTab: () => {},
    showInCraft: () => {},
  });
  const session = played();
  const cat = {
    craft: session.craft as CraftMessage,
    scene: tabOf(session.scene),
    drawn: drawnOf(tabOf(session.scene), session.parts, session.references),
  };
  const ids = new Set<string>();
  for (const { craft: record, scene: shownScene, drawn } of [
    cat,
    { craft, scene, drawn: DRAWN },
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
            for (const tab of [
              CRAFT_TOOLS,
              { inPiece: false, open: "aft", final: null },
              { inPiece: true, open: null, final: selected.things[0] ?? null },
            ])
              for (const tool of toolsOf(
                selected,
                record,
                shownScene,
                layers,
                drawn,
                tab,
              ))
                ids.add(tool.id);
        }
        walk(node.children);
      }
    };
    walk(record.tree);
  }
  expect([...ids].sort()).toEqual(
    [
      "as_all",
      "fit",
      "hinges",
      "isolate",
      "lattice",
      "loft",
      "open_in_tab",
      "outlines",
      "show_in_craft",
      "show_text",
    ].sort(),
  );
  for (const id of ids) expect(actions[id], id).toBeTypeOf("function");
});

test("the tools of a tab: Open in tab after Fit in the craft tab for a thing or a piece row of a piece; Show in craft and no Isolate in a piece tab", () => {
  const open = { inPiece: false, open: "aft", final: null };
  expect(shown(toolsFor(things("rudder_port")))).not.toContain(
    "Thing: open_in_tab",
  );
  const withOpen = shown(
    toolsOf(things("rudder_port"), craft, scene, new Layers(), DRAWN, open),
  );
  expect(withOpen.slice(0, 4)).toEqual([
    "Thing: show_text",
    "Thing: isolate [false]",
    "Thing: fit",
    "Thing: open_in_tab",
  ]);
  // a piece row with nothing selected: the one tool
  expect(
    shown(toolsOf(NOTHING, craft, scene, new Layers(), DRAWN, open)),
  ).toEqual(["Thing: open_in_tab"]);
  // a piece tab, as the page gives it: the piece in the form of the craft, the scene of the
  // piece (view/tab_scene.ts) and the id of the thing of the piece (aft of cat_mass). Show in
  // craft after Show text, no Isolate, no Open in tab; Fit and the layer switches of the part,
  // keyed by the id of the thing of the piece
  const { craft: massCraft, scene: massScene } = recordedScene("cat_mass");
  const tab = sceneOfTab(massScene, massCraft, "aft")!;
  const aftPiece = massCraft.pieces.find((p) => p.use === "aft")!;
  const aft = pieceCraft(massCraft, aftPiece);
  /** The tab as Workbench.svelte gives it for the selected thing `thing`. */
  const inPieceOf = (thing: string | null) => ({
    inPiece: true,
    open: "aft",
    final: thing === null ? null : finalOf(aftPiece, thing),
  });
  const inPiece = inPieceOf("piece.aft.rudder");
  const drawnAft: Drawn = {
    lattice: new Set(["piece.aft.rudder", "piece.aft.elevator"]),
    references: new Set(),
  };
  const layers = new Layers();
  const tools = toolsOf(
    things("piece.aft.rudder"),
    aft,
    tab,
    layers,
    drawnAft,
    inPiece,
  );
  expect(shown(tools)).toEqual([
    "Thing: show_text",
    "Thing: show_in_craft",
    "Thing: fit",
    "Display: loft [true]",
    "Display: lattice [false]",
    "Display: outlines [true]",
  ]);
  // the titles give the written name, not the id of the thing of the piece
  expect(tools.find((t) => t.id === "fit")!.title).toBe(
    "Fit: show all of rudder",
  );
  expect(tools.find((t) => t.id === "loft")!.title).toBe("Loft of rudder");
  for (const each of tools) expect(each.title ?? "").not.toContain("piece.");
  const run = actionsOf({
    layers,
    things: () => ["piece.aft.rudder"],
    showText: () => {},
    fit: () => {},
    openInTab: () => {},
    showInCraft: () => {},
  });
  run.lattice(tools.find((t) => t.id === "lattice")!);
  expect(layers.visibleOf("lattice", "piece.aft.rudder")).toBe(true);
  expect(layers.visibleOf("lattice", "rudder_stbd")).toBe(false);
  // a frame of the piece: Fit to its pivot
  expect(
    shown(
      toolsOf(
        things("piece.aft.frames.yaw"),
        aft,
        tab,
        new Layers(),
        drawnAft,
        inPieceOf("piece.aft.frames.yaw"),
      ),
    ),
  ).toEqual(["Thing: show_text", "Thing: show_in_craft", "Thing: fit"]);
  expect(
    fitTargets(
      things("piece.aft.frames.yaw"),
      aft,
      tab,
      new Layers(),
      drawnAft,
    ),
  ).toEqual(["piece.aft.frames.yaw"]);
  expect(
    shown(toolsOf(NOTHING, aft, tab, new Layers(), drawnAft, inPieceOf(null))),
  ).toEqual([]);
});

test("Show in craft is in the ribbon of a piece tab only when the selected thing has a copy in the craft (M7 of the final review)", () => {
  const { craft: massCraft, scene: massScene } = recordedScene("cat_mass");
  const strut = massCraft.pieces.find((p) => p.use === "front_strut")!;
  const id = "piece.front_strut.top.values";
  // the thing of the values of a piece in a craft whose top file has no `values` key: no
  // copy in the craft (`in_craft` is empty)
  const alone = {
    ...strut,
    things: { ...strut.things, [id]: { ...strut.things[id], in_craft: [] } },
  };
  const tab = sceneOfTab(massScene, massCraft, "front_strut")!;
  const ids = (piece: typeof strut) =>
    toolsOf(
      things(id),
      pieceCraft(massCraft, piece),
      tab,
      new Layers(),
      DRAWN,
      { inPiece: true, open: null, final: finalOf(piece, id) },
    ).map((t) => t.id);
  expect(finalOf(strut, id)).toBe("top.values");
  expect(ids(strut)).toEqual(["show_text", "show_in_craft"]);
  expect(finalOf(alone, id)).toBe(null);
  expect(ids(alone)).toEqual(["show_text"]);
});

test("each tool id is one time in the list", () => {
  for (const selected of [
    things("front_foil"),
    things("references.hull"),
    { ...NOTHING, group: "parts" },
  ]) {
    const ids = toolsFor(selected).map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
  }
});

test("the body, a radar, a propeller and a shaft: Show text, and Fit when their mark is drawn; no Isolate", () => {
  const marked = craftScene({
    ...message,
    propellers: minipocScene().scene.propellers,
    radars: minipocScene().scene.radars,
  });
  const tools = (selected: Selected, layers = new Layers()) =>
    shown(toolsOf(selected, craft, marked, layers, DRAWN));
  const fit = (selected: Selected, layers = new Layers()) =>
    fitTargets(selected, craft, marked, layers, DRAWN);
  // a selected thing always shows its mark: Fit
  for (const key of [BODY, "radar_port", "prop_stbd", "shaft_stbd"])
    expect(tools(things(key))).toEqual(["Thing: show_text", "Thing: fit"]);
  expect(fit(things("shaft_stbd"))).toEqual(["shaft_stbd"]);
  // with no scene nothing is drawn: Show text only
  expect(
    shown(toolsOf(things(BODY), craft, null, new Layers(), DRAWN)),
  ).toEqual(["Thing: show_text"]);
  // the group Mass draws each mass mark; the group Sensors only with the layer on
  expect(fit({ ...NOTHING, group: GROUP.mass })).toEqual([BODY]);
  const sensors = { ...NOTHING, group: "sensors" };
  expect(fit(sensors)).toEqual([]);
  expect(tools(sensors)).toEqual([]);
  const layers = new Layers();
  layers.set("mass", true);
  expect(fit(sensors, layers)).toEqual(["radar_port", "radar_stbd"]);
  expect(fit({ ...NOTHING, group: "propulsion" }, layers)).toEqual([
    "shaft_port",
    "shaft_stbd",
    "prop_port",
    "prop_stbd",
  ]);
});
