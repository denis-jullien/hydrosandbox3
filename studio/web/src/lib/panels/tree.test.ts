import { expect, test } from "vitest";
import type { PictureMessage, TreeNode } from "#lib/link/protocol.ts";
import { liveStep, recordedOf } from "#lib/testing/record.ts";
import {
  ancestorsOf,
  crumbLinks,
  crumbOf,
  filterTree,
  findNode,
  firstNode,
  hoverOf,
  keysOfTree,
  labelOf,
  massShown,
  meshShown,
  nodeOfSelection,
  openNodes,
  liveAfter,
  livePanelOf,
  rowsOf,
  targetOf,
  withLive,
} from "./tree.ts";

const small = recordedOf("small", "tree").nodes;
const minipoc = recordedOf("minipoc", "tree").nodes;

const node = (
  id: string,
  label: string,
  children: TreeNode[] = [],
): TreeNode => ({
  id,
  label,
  state: "good",
  count: null,
  note: null,
  thing: null,
  icon: "group",
  mark: null,
  inside: null,
  group: null,
  gate: null,
  built: false,
  shows: null,
  children,
});

/** The ids of the nodes of `nodes`, depth first. */
const ids = (nodes: TreeNode[]): string[] =>
  nodes.flatMap((n) => [n.id, ...ids(n.children)]);

/** A copy of `nodes` with `change` on each node, at any depth. */
const mapped = (
  nodes: TreeNode[],
  change: (n: TreeNode) => TreeNode,
): TreeNode[] =>
  nodes.map((n) => change({ ...n, children: mapped(n.children, change) }));

/** The node `id` of `nodes` (it must be there). */
const at = (nodes: TreeNode[], id: string): TreeNode => {
  const found = findNode(nodes, id);
  if (found === null) throw new Error(`no node ${id}`);
  return found;
};

test("the sections of the tree are SOURCES, CRAFT, SOLVE and RESULTS", () => {
  expect(small.map((n) => [n.id, n.label, n.icon])).toEqual([
    ["s/sources", "SOURCES", "section"],
    ["s/craft", "CRAFT", "section"],
    ["s/solve", "SOLVE", "section"],
    ["s/results", "RESULTS", "section"],
  ]);
  expect(minipoc.map((n) => n.label)).toEqual([
    "SOURCES",
    "CRAFT",
    "SOLVE",
    "RESULTS",
  ]);
});

test("the row of a thing is found by its thing; a flap row is below its foil", () => {
  const wing = firstNode(small, (n) => n.thing === "wing")!;
  expect(wing).toMatchObject({ id: "foils/wing", label: "wing", icon: "foil" });
  expect(wing.children.map((n) => [n.thing, n.inside, n.icon])).toEqual([
    ["flaps.flap", "flaps.flap", "flap"],
  ]);
  expect(firstNode(small, (n) => n.thing === "frames.rake")?.id).toBe(
    "joints/rake",
  );
});

test("the MiniPOC: Foils has three rows and Struts four; a group with no row is left out", () => {
  const craft = at(minipoc, "s/craft").children;
  const rows = (id: string) => craft.find((g) => g.id === id)!.children;
  expect(rows("foils").map((n) => n.label)).toEqual([
    "front_foil",
    "elevator_stbd",
    "elevator_port",
  ]);
  expect(rows("struts")).toHaveLength(4);
  expect(craft.map((g) => g.id)).toEqual([
    "mass",
    "foils",
    "struts",
    "pods",
    "propulsion",
    "sensors",
    "joints",
    "actuators",
  ]);
  // the SOURCES rows: a file that a part is built from has `built`; its eye shows its parts
  const sources = at(minipoc, "s/sources").children;
  expect(sources.map((n) => [n.label, n.built])).toEqual([
    ["assets/front_251017_v4.foil", true],
    ["assets/aft_251017_v5_5cm.foil", true],
    ["assets/minipoc_surfaces_and_points.stp", false],
    ["assets/MINIPOC_2m_cut.stl", false],
  ]);
  expect(sources[3].shows).toEqual(["references.MINIPOC_2m_cut"]);
});

test("the filter keeps a node whose child matches", () => {
  const tree = [
    node("foils", "Foils", [
      node("foils/rudder_port", "rudder_port"),
      node("foils/elevator_port", "elevator_port"),
    ]),
    node("joints", "Joints", [node("joints/rake", "rake")]),
  ];
  expect(ids(filterTree(tree, "RUDDER"))).toEqual([
    "foils",
    "foils/rudder_port",
  ]);
  // a node that matches keeps all of its children
  expect(ids(filterTree(tree, "foils"))).toEqual([
    "foils",
    "foils/rudder_port",
    "foils/elevator_port",
  ]);
  expect(filterTree(tree, "  ")).toBe(tree);
  expect(filterTree(tree, "nothing")).toEqual([]);
});

test("the filter `fla` on the small tree keeps the wing and its flap", () => {
  expect(ids(filterTree(small, "fla"))).toEqual([
    "s/craft",
    "foils",
    "foils/wing",
    "foils/wing/flaps/flap",
  ]);
});

test("the ancestors of a node, the outermost first", () => {
  expect(ancestorsOf(minipoc, "joints/rake_port")).toEqual([
    "s/craft",
    "joints",
    "joints/yaw_port",
  ]);
  expect(ancestorsOf(small, "foils/wing/flaps/flap")).toEqual([
    "s/craft",
    "foils",
    "foils/wing",
  ]);
  expect(ancestorsOf(small, "foils")).toEqual(["s/craft"]);
  expect(ancestorsOf(small, "s/craft")).toEqual([]);
  expect(ancestorsOf(small, "no/such/node")).toEqual([]);
});

test("at the first tree the sections and Foils are open, and each group with a fault", () => {
  const first = openNodes(null, null, small);
  expect([...first].sort()).toEqual([
    "foils",
    "s/craft",
    "s/results",
    "s/solve",
    "s/sources",
  ]);
  const withFault = mapped(small, (n) =>
    n.id === "joints" ? { ...n, mark: "fault" as const } : n,
  );
  expect(openNodes(null, null, withFault).has("joints")).toBe(true);
  // a new tree: the open nodes stay by id, a person's close stays, a new fault opens with the
  // nodes above it
  const closed = new Set(["pods"]); // the person closed the sections and Foils
  const next = openNodes(closed, small, withFault);
  expect([...next].sort()).toEqual(["joints", "pods", "s/craft"]);
  // the same fault again does not open it again
  expect([...openNodes(new Set(), withFault, withFault)]).toEqual([]);
  // Foils does not open again after the first tree
  expect(openNodes(new Set(), small, small).has("foils")).toBe(false);
});

test("a row shows its label alone; its hover gives the word of its mark, its note and its count", () => {
  expect(labelOf(at(small, "foils"))).toBe("Foils");
  expect(labelOf(at(small, "s/craft"))).toBe("CRAFT");
  expect(hoverOf(at(small, "foils"))).toBe("(2)");
  expect(hoverOf(at(small, "checks"))).toBe("checked · 25 of 25 good (25)");
  expect(hoverOf(at(small, "mesh"))).toBe(
    "checked · the mesh is current: 25 of 25 checks good",
  );
  expect(hoverOf(at(small, "tables"))).toBe("no drag tables");
  expect(hoverOf(at(small, "s/craft"))).toBe(null);
  expect(hoverOf({ ...at(small, "foils/wing"), mark: "fault" })).toBe("fault");
  expect(
    hoverOf({ ...at(small, "foils"), mark: "fault", note: "a fault" }),
  ).toBe("fault · a fault (2)");
});

test("the hover of a kept result that is out of date gives its note, not the word of its ring", () => {
  const old: TreeNode = {
    ...node("results/0123456789ab", "trim 6 m/s"),
    state: "old",
    mark: "unchecked",
    note: "out of date: mass",
  };
  expect(hoverOf(old)).toBe("out of date: mass");
});

/** A selection of `things` only. */
const things = (list: string[], inside: string | null = null) => ({
  things: list,
  inside,
  group: null,
  gate: null,
});

test("the node of the selection: the clicked node when it holds the thing, else the first node of the thing", () => {
  expect(nodeOfSelection(minipoc, things(["rudder_port"]), null)).toBe(
    "struts/rudder_port",
  );
  expect(
    nodeOfSelection(minipoc, things(["rudder_port"]), "foils/front_foil"),
  ).toBe("struts/rudder_port");
  expect(nodeOfSelection(minipoc, things(["frames.rake_port"]), null)).toBe(
    "joints/rake_port",
  );
  expect(nodeOfSelection(minipoc, things([]), "foils/front_foil")).toBe(null);
  // two things selected: the clicked row of the second stays the row of the selection; with
  // no click, the row of the first
  const pair = things(["rudder_stbd", "rudder_port"]);
  expect(nodeOfSelection(minipoc, pair, "struts/rudder_port")).toBe(
    "struts/rudder_port",
  );
  expect(nodeOfSelection(minipoc, pair, null)).toBe("struts/rudder_stbd");
  // a flap: its own row
  const flap = things(["flaps.flap_port"], "flaps.flap_port");
  expect(nodeOfSelection(minipoc, flap, null)).toBe(
    "foils/front_foil/flaps/flap_port",
  );
  // a group, and a place inside that no row has: the row of the group
  const none = { things: [], inside: null, group: null, gate: null };
  expect(nodeOfSelection(minipoc, { ...none, group: "foils" }, null)).toBe(
    "foils",
  );
  const away = { ...none, group: "foils", inside: "gone" };
  expect(nodeOfSelection(minipoc, away, null)).toBe("foils");
  expect(nodeOfSelection(minipoc, { ...none, gate: "gone" }, null)).toBe(null);
});

test("the target of a row: a thing with its place inside, a group, a gate; none for a section and a row with no key", () => {
  expect(targetOf(at(small, "foils/wing/flaps/flap"))).toEqual({
    things: ["flaps.flap"],
    inside: "flaps.flap",
  });
  expect(targetOf(at(small, "struts/stay"))).toEqual({
    things: ["stay"],
    inside: null,
  });
  expect(targetOf(at(small, "files/hull.stl"))).toEqual({
    things: ["files.hull.stl"],
    inside: null,
  });
  expect(targetOf(at(small, "settings"))).toEqual({
    things: ["solve"],
    inside: null,
  });
  expect(targetOf(at(small, "foils"))).toEqual({
    group: "foils",
    inside: null,
  });
  const gate = { ...node("checks/normals", "normals"), gate: "normals" };
  expect(targetOf(gate)).toEqual({ gate: "normals" });
  expect(targetOf(at(small, "s/craft"))).toBe(null);
  // Mesh and Checks select their groups
  expect(targetOf(at(small, "mesh"))).toEqual({ group: "mesh", inside: null });
  expect(targetOf(at(small, "checks"))).toEqual({
    group: "checks",
    inside: null,
  });
});

test("the crumb of a row: the section as its first item, then each row down to the row", () => {
  const labels = (id: string) => crumbOf(minipoc, id).map((item) => item.label);
  expect(crumbOf(minipoc, "struts/rudder_port")).toEqual([
    { id: "", label: "Craft" },
    { id: "struts", label: "Struts" },
    { id: "struts/rudder_port", label: "rudder_port" },
  ]);
  expect(labels("files/assets/MINIPOC_2m_cut.stl")).toEqual([
    "Sources",
    "assets/MINIPOC_2m_cut.stl",
  ]);
  expect(labels("foils/front_foil/flaps/flap_port")).toEqual([
    "Craft",
    "Foils",
    "front_foil",
    "flap_port",
  ]);
  expect(labels("mesh")).toEqual(["Solve", "Mesh"]);
  expect(labels("results")).toEqual(["Results", "Kept results"]);
  expect(crumbOf(minipoc, "s/craft")).toEqual([{ id: "", label: "Craft" }]);
  expect(crumbOf(minipoc, "no/such/row")).toEqual([]);
});

test("the links of the crumb: a step that selects something is a link (its id); a section and a row with no key are words", () => {
  expect(crumbLinks(minipoc, "joints/rake_port")).toEqual([
    { id: "", label: "Craft" },
    { id: "joints", label: "Joints" },
    { id: "joints/yaw_port", label: "yaw_port" },
    { id: "joints/rake_port", label: "rake_port" },
  ]);
  expect(crumbLinks(minipoc, "mesh")).toEqual([
    { id: "", label: "Solve" },
    { id: "mesh", label: "Mesh" },
  ]);
  expect(crumbLinks(minipoc, "no/such/row")).toEqual([]);
});

test("the keys of a tree: each group and each gate that its rows give, one time each, and the places inside", () => {
  const keys = keysOfTree(minipoc);
  expect(keys.groups).toEqual([
    "mass",
    "foils",
    "struts",
    "pods",
    "propulsion",
    "sensors",
    "joints",
    "actuators",
    "mesh",
    "checks",
  ]);
  expect(keys.gates).toEqual([
    "loft_volume_positive",
    "loft_min_thickness",
    "chordwise_min",
    "ring_aspect",
    "ring_min_width",
    "junction_clearance",
    "normals",
    "step_ratio",
  ]);
  expect(keys.places).toEqual([
    { thing: "flaps.flap_port", group: null, inside: "flaps.flap_port" },
    { thing: "flaps.flap_stbd", group: null, inside: "flaps.flap_stbd" },
  ]);
  expect(keysOfTree([])).toEqual({ groups: [], gates: [], places: [] });
});

test("the lattice of each part shows for the groups Mesh and Checks (by their ids of the protocol) and for a gate", () => {
  const none = { things: [], inside: null, group: null, gate: null };
  expect(meshShown({ ...none, group: "mesh" })).toBe(true);
  expect(meshShown({ ...none, group: "checks" })).toBe(true);
  expect(meshShown({ ...none, gate: "normals" })).toBe(true);
  expect(meshShown({ ...none, group: "foils" })).toBe(false);
  expect(meshShown(things(["wing"]))).toBe(false);
  expect(meshShown(none)).toBe(false);
});

test("the mass marks show for the group Mass (by its id of the protocol), not for a thing in it", () => {
  const none = { things: [], inside: null, group: null, gate: null };
  expect(massShown({ ...none, group: "mass" })).toBe(true);
  expect(massShown({ ...none, group: "mesh" })).toBe(false);
  expect(massShown({ ...none, gate: "normals" })).toBe(false);
  expect(massShown(things(["body"]))).toBe(false);
  expect(massShown(none)).toBe(false);
});

test("the rows of the block Tree: the icon and the mark of each node, its label, its hover text; a section is a header", () => {
  const rows = rowsOf(small);
  expect(ids(small)).toEqual(
    rows.flatMap(function walk(row): string[] {
      return [row.id, ...row.children.flatMap(walk)];
    }),
  );
  // the four sections are headers; no other row is one
  expect(rows.map((row) => [row.label, row.header, row.icon])).toEqual([
    ["SOURCES", true, "section"],
    ["CRAFT", true, "section"],
    ["SOLVE", true, "section"],
    ["RESULTS", true, "section"],
  ]);
  const craft = rows[1].children;
  expect(craft.every((row) => !row.header && row.icon === "group")).toBe(true);
  expect(rows[2].children.find((row) => row.id === "checks")).toMatchObject({
    label: "Checks",
    icon: "checks",
    mark: "checked",
    hover: "checked · 25 of 25 good (25)",
  });
  // a row with no mark, no note and no count has no hover text
  expect(craft.find((row) => row.id === "actuators")!.children[0]).toEqual({
    id: "actuators/rake",
    label: "rake",
    icon: "actuator",
    mark: null,
    hover: null,
    header: false,
    eye: null,
    built: false,
    children: [],
  });
  expect(rowsOf([])).toEqual([]);
});

test("a row of SOURCES has its eye and the mark of a file that a part is built from; a row with no shows has no eye", () => {
  const off = new Set(["files/assets/aft_251017_v5_5cm.foil"]);
  const rows = rowsOf(minipoc, null, (id) =>
    id.startsWith("files/") ? !off.has(id) : null,
  );
  expect(
    rows[0].children.map((row) => [row.label, row.eye, row.built, row.icon]),
  ).toEqual([
    ["assets/front_251017_v4.foil", true, true, "foil_file"],
    ["assets/aft_251017_v5_5cm.foil", false, true, "foil_file"],
    ["assets/minipoc_surfaces_and_points.stp", true, false, "reference"],
    ["assets/MINIPOC_2m_cut.stl", true, false, "reference"],
  ]);
  expect(rows[1].children[0].eye).toBe(null);
  // with no eyes given, no row has one
  expect(rowsOf(minipoc)[0].children.every((row) => row.eye === null)).toBe(
    true,
  );
});

test("a row of SOURCES whose file is in picture.files has the mark busy from loading until the picture is complete or failed", () => {
  const picture = (state: PictureMessage["state"]): PictureMessage => ({
    type: "picture",
    picture: 2,
    state,
    cause: "file",
    files: ["hull.stl"],
    t_s: 0,
  });
  const markOf = (state: PictureMessage["state"]) =>
    rowsOf(small, picture(state))[0].children.find(
      (row) => row.id === "files/hull.stl",
    )!;
  expect(findNode(small, "files/hull.stl")!.mark).toBe(null);
  for (const state of ["loading", "shape"] as const) {
    expect(markOf(state).mark, state).toBe("busy");
    expect(markOf(state).hover, state).toMatch(/^waits/);
  }
  for (const state of ["complete", "failed"] as const)
    expect(markOf(state).mark, state).toBe(null);
  // a change of the craft file alone: no row of SOURCES is busy
  const craftFile = { ...picture("loading"), files: [] };
  expect(rowsOf(small, craftFile)[0].children.map((row) => row.mark)).toEqual([
    null,
  ]);
});

// The section LIVE (design 8.1): the server makes its rows in `live_tree`.

const live = recordedOf("live_minipoc", "live_tree", liveStep("running")).nodes;

test("the nodes of live_tree come after the nodes of tree", () => {
  const both = withLive(minipoc, live);
  expect(both.map((n) => n.id)).toEqual([
    "s/sources",
    "s/craft",
    "s/solve",
    "s/results",
    "s/live",
  ]);
  expect(both.slice(0, 4)).toEqual(minipoc);
  expect(withLive(minipoc, [])).toBe(minipoc);
  expect(crumbOf(both, "live/plant")).toEqual([
    { id: "", label: "Live" },
    { id: "live/plant", label: "Plant" },
  ]);
});

test("a row with the thing live.plant opens the Plant panel, live.diagnostics.<name> the diagnostics panel", () => {
  const plant = at(live, "live/plant");
  expect(plant.thing).toBe("live.plant");
  expect(targetOf(plant)).toEqual({ things: ["live.plant"], inside: null });
  expect(livePanelOf(plant.thing)).toEqual({ panel: "plant" });
  const timing = at(live, "live/diagnostics/hs_plant: timing");
  expect(livePanelOf(timing.thing)).toEqual({
    panel: "diagnostic",
    name: "hs_plant: timing",
  });
  // a name with a point in it stays whole
  expect(livePanelOf("live.diagnostics.a.b: c")).toEqual({
    panel: "diagnostic",
    name: "a.b: c",
  });
  expect(livePanelOf(at(live, "live/plots/flight").thing)).toEqual({
    panel: "plot",
    name: "flight",
  });
  // the rows Diagnostics and Plots and the section select nothing
  expect(targetOf(at(live, "live/diagnostics"))).toBe(null);
  expect(targetOf(at(live, "live/plots"))).toBe(null);
  expect(targetOf(at(live, "s/live"))).toBe(null);
  // a thing of the craft, and a key of live with no panel
  expect(livePanelOf("frames.rake_port")).toBe(null);
  expect(livePanelOf("live.other")).toBe(null);
  expect(livePanelOf(null)).toBe(null);
});

test("a row of LIVE has its count, else its short note, after its name; the rows of the craft have none", () => {
  const rows = rowsOf(withLive(minipoc, live));
  const all = (list: typeof rows): typeof rows =>
    list.flatMap((row) => [row, ...all(row.children)]);
  const byId = new Map(all(rows).map((row) => [row.id, row]));
  expect(byId.get("s/live")?.after).toBe("running");
  expect(byId.get("live/plant")?.after).toBe("running");
  // the record has warn statuses only: no mark, so no count (design 8.1)
  expect(byId.get("live/diagnostics")?.after).toBe(undefined);
  expect(byId.get("live/diagnostics/hs_plant: timing")?.after).toBe("in time");
  // a long note stays in the hover text only
  expect(
    byId.get("live/diagnostics/hs_plant: drag_table_low_confidence")?.after,
  ).toBe(undefined);
  expect(byId.get("live/plots")?.after).toBe(undefined);
  for (const row of all(rows).filter((row) => !row.id.match(/^(s\/)?live/)))
    expect(row, row.id).not.toHaveProperty("after");
  // the rule on one node
  const plant = at(live, "live/plant");
  expect(liveAfter({ ...plant, note: "x".repeat(32) })).toBe("x".repeat(32));
  expect(liveAfter({ ...plant, note: "x".repeat(33) })).toBe(null);
  expect(liveAfter({ ...plant, note: "", count: null })).toBe(null);
  expect(liveAfter({ ...plant, note: "running", count: 2 })).toBe("! 2");
});
