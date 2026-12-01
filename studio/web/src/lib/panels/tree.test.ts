import { expect, test } from "vitest";
import type {
  CraftMessage,
  ReferenceMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  ancestorsOf,
  crumbLinks,
  crumbOf,
  filterTree,
  findNode,
  hoverOf,
  keysOfTree,
  labelOf,
  massShown,
  meshShown,
  nodeOfSelection,
  openNodes,
  rowsOf,
  targetOf,
  withReferenceGroups,
} from "./tree.ts";

const record = recorded();
const crafts = record
  .map((r) => r.message)
  .filter((m): m is CraftMessage => m.type === "craft");
const reference = record.find((r) => r.message.type === "reference")!
  .message as ReferenceMessage;
const mistake = recordedCraft("mistake_key");
const minipoc = recordedCraft("minipoc").craft.tree;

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
  error: null,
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

test("the filter keeps a node whose child matches", () => {
  const tree = [
    node("parts", "Parts", [
      node("parts/aft", "aft", [
        node("parts/aft/rudder_port", "rudder_port"),
        node("parts/aft/elevator_port", "elevator_port"),
      ]),
      node("parts/front_foil", "front_foil"),
    ]),
    node("values", "Values", [node("values/beam_m", "beam_m")]),
  ];
  expect(ids(filterTree(tree, "RUDDER"))).toEqual([
    "parts",
    "parts/aft",
    "parts/aft/rudder_port",
  ]);
  // a node that matches keeps all of its children
  expect(ids(filterTree(tree, "aft"))).toEqual([
    "parts",
    "parts/aft",
    "parts/aft/rudder_port",
    "parts/aft/elevator_port",
  ]);
  expect(filterTree(tree, "  ")).toBe(tree);
  expect(filterTree(tree, "nothing")).toEqual([]);
});

test("the filter on the recorded tree keeps the nodes of the rudders only", () => {
  const kept = ids(filterTree(crafts[1].tree, "rudder"));
  expect(kept).toContain("s/craft");
  expect(kept).toContain("parts/aft/rudder_port");
  expect(kept).toContain("values/y_rudder_m");
  expect(kept).not.toContain("parts/front_foil");
  expect(kept).not.toContain("values/beam_m");
  expect(kept).not.toContain("s/sources");
});

test("the groups of a reference are rows below its row inside SOURCES after its message", () => {
  const tree = crafts[1].tree;
  const before = at(tree, "references");
  expect(before.children[0].children).toEqual([]);
  const references = new Map<string, ReferenceData>([
    ["planform", { message: reference, arrays: null, current: true }],
  ]);
  const after = withReferenceGroups(tree, references);
  const file = at(after, "references/planform");
  expect(file.thing).toBe("references.planform");
  expect(file.children.map((n) => n.label)).toEqual(["front_foil_planform"]);
  expect(file.children[0]).toEqual({
    id: "references/planform/front_foil_planform",
    label: "front_foil_planform",
    state: "good",
    count: 4, // its triangles
    note: null,
    thing: "references.planform",
    icon: "cadgroup",
    mark: null,
    inside: null,
    group: null,
    gate: null,
    error: null,
    children: [],
  });
  expect(ancestorsOf(after, "references/planform/front_foil_planform")).toEqual(
    ["s/sources", "references", "references/planform"],
  );
  expect(at(after, "parts")).toBe(at(tree, "parts")); // the other groups stay
  expect(before.children[0].children).toEqual([]); // the tree of the message stays
  // a reference with an error shows the message of the error
  const failed: ReferenceMessage = {
    type: "reference",
    t_s: 0,
    name: "planform",
    file: "planform.stl",
    error: {
      kind: "ReferenceError",
      message: "the file has no triangle",
      file: "planform.stl",
      line: null,
      column: null,
    },
    marks: { "references/planform": "fault", references: "fault" },
  };
  const broken = withReferenceGroups(
    tree,
    new Map([["planform", { message: failed, arrays: null, current: true }]]),
  );
  const bad = at(broken, "references/planform");
  expect(bad.note).toBe("the file has no triangle");
  expect(bad.children).toEqual([]);
  // the page makes no state: the states stay those of the craft message
  expect(bad.state).toBe(at(tree, "references/planform").state);
  expect(at(broken, "references").state).toBe(at(tree, "references").state);
  // the marks of the message, as the server gives them
  expect(at(broken, "references/planform").mark).toBe("fault");
  expect(at(broken, "references").mark).toBe("fault");
  // a tree with no References is the same
  const none = mapped(tree, (n) => ({
    ...n,
    children: n.children.filter((c) => c.id !== "references"),
  }));
  expect(withReferenceGroups(none, references)).toEqual(none);
});

test("a reference read in this session has the marks of its message at once; one of an earlier session keeps the marks of the craft", () => {
  const tree = crafts[0].tree; // the reference waits for its job
  const group = (nodes: TreeNode[]) => at(nodes, "references");
  const read = (current: boolean) =>
    new Map<string, ReferenceData>([
      ["planform", { message: reference, arrays: null, current }],
    ]);
  expect([group(tree).mark, group(tree).children[0].mark]).toEqual([
    "busy",
    "busy",
  ]);
  const now = group(withReferenceGroups(tree, read(true)));
  // the marks of the recorded message: the reference is read, nothing waits
  expect(reference.marks).toEqual({
    "references/planform": null,
    references: null,
  });
  expect([now.mark, now.children[0].mark]).toEqual([null, null]);
  const before = group(withReferenceGroups(tree, read(false)));
  expect([before.mark, before.children[0].mark]).toEqual(["busy", "busy"]);
  expect(before.children[0].children).toHaveLength(1); // its groups are still listed
  // a stopped read is not checked, as in the tree of the server
  const stopped: ReferenceMessage = {
    type: "reference",
    t_s: 0,
    name: "planform",
    file: "planform.stl",
    error: {
      kind: "Stopped",
      message: "the reading of the reference was stopped",
      file: null,
      line: null,
      column: null,
    },
    marks: { "references/planform": "unchecked", references: "unchecked" },
  };
  const gone = group(
    withReferenceGroups(
      tree,
      new Map([
        ["planform", { message: stopped, arrays: null, current: true }],
      ]),
    ),
  );
  expect([gone.mark, gone.children[0].mark]).toEqual([
    "unchecked",
    "unchecked",
  ]);
});

test("the ancestors of a node, the outermost first, two levels deeper than the groups", () => {
  const tree = crafts[1].tree;
  expect(ancestorsOf(tree, "parts/aft/rudder_port")).toEqual([
    "s/craft",
    "parts",
    "parts/aft",
  ]);
  expect(ancestorsOf(tree, "parts/front_foil/flaps/front_flap_port")).toEqual([
    "s/craft",
    "parts",
    "parts/front_foil",
  ]);
  expect(ancestorsOf(tree, "joints/rake_port")).toEqual([
    "s/craft",
    "joints",
    "joints/body",
    "joints/yaw_port",
  ]);
  expect(ancestorsOf(tree, "parts")).toEqual(["s/craft"]);
  expect(ancestorsOf(tree, "s/craft")).toEqual([]);
  expect(ancestorsOf(tree, "no/such/node")).toEqual([]);
});

test("a node is found at any depth", () => {
  const tree = crafts[1].tree;
  expect(findNode(tree, "joints/rake_port")).toMatchObject({
    label: "rake_port",
    thing: "frames.rake_port",
    icon: "joint",
  });
  expect(findNode(tree, "mesh/normals")).toMatchObject({
    gate: "normals",
    icon: "gate",
  });
  expect(findNode(tree, "no/such/node")).toBe(null);
});

test("at the first tree both sections are open, each group with a fault, and Parts when the craft builds", () => {
  // on the recorded session: the craft builds, so Parts is open at the first open
  const first = openNodes(null, null, crafts[0].tree, true);
  expect([...first].sort()).toEqual(["parts", "s/craft", "s/sources"]);
  // a craft that does not build: the sections, and the groups with a fault
  expect([...openNodes(null, null, crafts[0].tree, false)].sort()).toEqual([
    "s/craft",
    "s/sources",
  ]);
  expect([...openNodes(null, null, mistake.craft.tree, false)].sort()).toEqual([
    "parts",
    "s/craft",
    "s/sources",
  ]);
  const withFault = mapped(crafts[1].tree, (n) =>
    n.id === "values" ? { ...n, mark: "fault" as const } : n,
  );
  // a fault of a whole file: the server marks each group but Mesh; each opens
  const whole = mapped(mistake.craft.tree, (n) =>
    n.icon === "group" && n.id !== "mesh"
      ? { ...n, state: "error" as const, mark: "fault" as const }
      : n,
  );
  expect([...openNodes(null, null, whole, false)].sort()).toEqual([
    "joints",
    "mass",
    "parts",
    "references",
    "s/craft",
    "s/sources",
    "servos",
    "sources",
    "values",
  ]);
  const start = openNodes(null, null, withFault, true);
  expect(start.has("values")).toBe(true);
  expect(start.has("joints")).toBe(false);
  // a new craft: the open nodes stay by id, a person's close stays, a new fault opens with
  // the nodes above it
  const closed = new Set(["joints/body"]); // the person closed CRAFT, Parts and SOURCES
  const next = openNodes(closed, crafts[1].tree, withFault, true, true);
  expect([...next].sort()).toEqual(["joints/body", "s/craft", "values"]);
  // the same fault again does not open it again
  expect([...openNodes(new Set(), withFault, withFault, true, true)]).toEqual(
    [],
  );
});

test("Parts opens at the first craft that builds, also after crafts that did not build", () => {
  const broken = openNodes(null, null, crafts[0].tree, false);
  expect(broken.has("parts")).toBe(false);
  // a later craft builds: Parts opens one time
  const built = openNodes(broken, crafts[0].tree, crafts[1].tree, true, false);
  expect(built.has("parts")).toBe(true);
  // the person closes it; a next craft that builds keeps it closed
  const closed = new Set([...built].filter((id) => id !== "parts"));
  expect(
    openNodes(closed, crafts[1].tree, crafts[1].tree, true, true).has("parts"),
  ).toBe(false);
  // the tree of a piece: its Parts by its group (the id has the prefix of the piece)
  const aft = crafts[1].pieces.find((p) => p.use === "aft")!.tree;
  expect(openNodes(null, null, aft, true).has("piece/aft/parts")).toBe(true);
});

test("a row shows its label alone; its hover gives the word of its mark, its note and its count", () => {
  const tree = crafts[1].tree;
  expect(labelOf(at(tree, "parts"))).toBe("Parts");
  expect(labelOf(at(tree, "parts/aft"))).toBe("aft");
  expect(labelOf(at(tree, "s/craft"))).toBe("CRAFT");
  expect(hoverOf(at(tree, "parts"))).toBe("checked (7)");
  expect(hoverOf(at(tree, "parts/aft"))).toBe("checked · piece aft.yaml (4)");
  expect(hoverOf(at(tree, "mesh/normals"))).toBe("checked · 7 of 7 good (7)");
  expect(hoverOf(at(tree, "values/beam_m"))).toBe("0.94"); // no mark
  expect(hoverOf(at(tree, "s/craft"))).toBe(null);
  expect(hoverOf(at(crafts[0].tree, "references/planform"))).toBe(
    "waits · planform.stl",
  );
  // a fault: the note is the message of the core, after the word of the mark (one time)
  const message = mistake.craft.errors[0].message!;
  expect(at(mistake.craft.tree, "parts").note).toBe(message);
  expect(hoverOf(at(mistake.craft.tree, "parts"))).toBe(
    `fault · ${message} (7)`,
  );
  // a fault with no note: the word
  expect(hoverOf({ ...at(tree, "parts/front_foil"), mark: "fault" })).toBe(
    "fault",
  );
  expect(hoverOf(at(mistake.craft.tree, "mesh"))).toBe(
    "not checked · the craft does not build",
  );
});

/** A selection of `things` only. */
const things = (list: string[], inside: string | null = null) => ({
  things: list,
  inside,
  group: null,
  gate: null,
});

test("the node of the selection: the clicked node when it holds the thing, else the first node of the thing", () => {
  const tree = crafts[1].tree;
  expect(nodeOfSelection(tree, things(["rudder_port"]), null)).toBe(
    "parts/aft/rudder_port",
  );
  expect(nodeOfSelection(tree, things(["front_foil"]), null)).toBe(
    "parts/front_foil",
  );
  expect(
    nodeOfSelection(tree, things(["rudder_port"]), "parts/front_foil"),
  ).toBe("parts/aft/rudder_port");
  expect(nodeOfSelection(tree, things(["frames.rake_port"]), null)).toBe(
    "joints/rake_port",
  );
  expect(nodeOfSelection(tree, things([]), "parts/front_foil")).toBe(null);
  // a group row of a reference holds the thing of its file: the clicked row stays
  const withGroups = withReferenceGroups(
    tree,
    new Map<string, ReferenceData>([
      ["planform", { message: reference, arrays: null, current: true }],
    ]),
  );
  const groupRow = at(withGroups, "references/planform").children[0].id;
  expect(
    nodeOfSelection(withGroups, things(["references.planform"]), groupRow),
  ).toBe(groupRow);
  // two things selected (the two copies of a piece from the text): the clicked row of the
  // second stays the row of the selection; with no click, the row of the first
  const pair = things(["rudder_stbd", "rudder_port"]);
  expect(nodeOfSelection(tree, pair, "parts/aft/rudder_port")).toBe(
    "parts/aft/rudder_port",
  );
  expect(nodeOfSelection(tree, pair, null)).toBe("parts/aft/rudder_stbd");
  expect(nodeOfSelection(tree, pair, "parts/front_foil")).toBe(
    "parts/aft/rudder_stbd",
  );
});

test("the target of a row: a thing with its place inside, a group with its place inside, a gate; none for a section, a piece and a frame with no joint", () => {
  expect(targetOf(at(minipoc, "parts/front_foil/flaps/port_half"))).toEqual({
    things: ["front_foil"],
    inside: "flaps.port_half",
  });
  expect(targetOf(at(minipoc, "parts/aft/rudder_port"))).toEqual({
    things: ["rudder_port"],
    inside: null,
  });
  expect(targetOf(at(minipoc, "values/flap_eta"))).toEqual({
    group: "values",
    inside: "flap_eta",
  });
  expect(targetOf(at(minipoc, "sources/front_strut/front"))).toEqual({
    group: "sources",
    inside: "front_strut/front",
  });
  expect(targetOf(at(minipoc, "mesh"))).toEqual({
    group: "mesh",
    inside: null,
  });
  expect(targetOf(at(minipoc, "mesh/normals"))).toEqual({ gate: "normals" });
  expect(targetOf(at(minipoc, "parts/aft"))).toBe(null);
  expect(targetOf(at(minipoc, "s/craft"))).toBe(null);
  expect(targetOf(at(minipoc, "joints/body"))).toBe(null);
});

test("a group node with a thing (Values: its table reads the thing of the node) selects the group, not the thing", () => {
  const pieces = recordedCraft("minipoc").craft.pieces;
  const strut = pieces.find((p) => p.use === "front_strut")!;
  const own = findNode(strut.tree, "piece/front_strut/values")!;
  expect(own.thing).toBe("piece.front_strut.top.values");
  expect(targetOf(own)).toEqual({ group: "values", inside: null });
  // the craft node has the thing too (the server gives it; the page makes no id)
  const values = at(minipoc, "values");
  expect(values.thing).toBe("top.values");
  expect(targetOf(values)).toEqual({ group: "values", inside: null });
});

test("the node of each form of the selection on the MiniPOC tree", () => {
  const none = { things: [], inside: null, group: null, gate: null };
  // a place inside a thing: the row of the flap, also with no click
  expect(
    nodeOfSelection(minipoc, things(["front_foil"], "flaps.stbd_half"), null),
  ).toBe("parts/front_foil/flaps/stbd_half");
  // the clicked flap row with the foil alone (a pick in the view): the row of the foil
  expect(
    nodeOfSelection(
      minipoc,
      things(["front_foil"]),
      "parts/front_foil/flaps/port_half",
    ),
  ).toBe("parts/front_foil");
  expect(
    nodeOfSelection(
      minipoc,
      things(["front_foil"], "flaps.port_half"),
      "parts/front_foil/flaps/port_half",
    ),
  ).toBe("parts/front_foil/flaps/port_half");
  // a part in a piece: the row of the part, not of the piece
  expect(nodeOfSelection(minipoc, things(["rudder_port"]), null)).toBe(
    "parts/aft/rudder_port",
  );
  expect(nodeOfSelection(minipoc, { ...none, group: "values" }, null)).toBe(
    "values",
  );
  expect(
    nodeOfSelection(
      minipoc,
      { ...none, group: "values", inside: "flap_eta" },
      null,
    ),
  ).toBe("values/flap_eta");
  expect(
    nodeOfSelection(
      minipoc,
      { ...none, group: "sources", inside: "front_strut/front" },
      null,
    ),
  ).toBe("sources/front_strut/front");
  expect(nodeOfSelection(minipoc, { ...none, gate: "normals" }, null)).toBe(
    "mesh/normals",
  );
  expect(nodeOfSelection(minipoc, { ...none, group: "mesh" }, null)).toBe(
    "mesh",
  );
  // a place inside that no row has: the row of the group, as for a thing
  expect(
    nodeOfSelection(
      minipoc,
      { ...none, group: "values", inside: "gone" },
      null,
    ),
  ).toBe("values");
  expect(
    nodeOfSelection(minipoc, things(["front_foil"], "flaps.gone"), null),
  ).toBe("parts/front_foil");
  expect(nodeOfSelection(minipoc, none, "mesh")).toBe(null);
  expect(nodeOfSelection(minipoc, { ...none, gate: "gone" }, null)).toBe(null);
});

test("the crumb of a row: the section as its first item, then each row down to the row", () => {
  const labels = (id: string) => crumbOf(minipoc, id).map((item) => item.label);
  expect(labels("parts/aft/rudder_port")).toEqual([
    "Craft",
    "Parts",
    "aft",
    "rudder_port",
  ]);
  expect(crumbOf(minipoc, "parts/aft/rudder_port")).toEqual([
    { id: "", label: "Craft" },
    { id: "parts", label: "Parts" },
    { id: "parts/aft", label: "aft" },
    { id: "parts/aft/rudder_port", label: "rudder_port" },
  ]);
  expect(labels("references/hull")).toEqual(["Sources", "References", "hull"]);
  expect(labels("parts/front_foil/flaps/port_half")).toEqual([
    "Craft",
    "Parts",
    "front_foil",
    "port_half",
  ]);
  expect(labels("mesh")).toEqual(["Craft", "Mesh"]);
  expect(crumbOf(minipoc, "s/craft")).toEqual([{ id: "", label: "Craft" }]);
  expect(crumbOf(minipoc, "no/such/row")).toEqual([]);
});

test("the links of the crumb: a step that selects something is a link (its id); a section and a piece are words (the id is empty)", () => {
  expect(crumbLinks(minipoc, "parts/aft/rudder_port")).toEqual([
    { id: "", label: "Craft" },
    { id: "parts", label: "Parts" },
    { id: "", label: "aft" }, // a piece selects nothing
    { id: "parts/aft/rudder_port", label: "rudder_port" },
  ]);
  expect(crumbLinks(minipoc, "joints/body")).toEqual([
    { id: "", label: "Craft" },
    { id: "joints", label: "Joints" },
    { id: "", label: "body" }, // a frame with no joint selects nothing
  ]);
  expect(crumbLinks(minipoc, "no/such/row")).toEqual([]);
});

test("the keys of a tree: each group and each gate that its rows give, one time each", () => {
  const keys = keysOfTree(minipoc);
  expect(keys.groups).toEqual([
    "references",
    "sources",
    "values",
    "parts",
    "joints",
    "servos",
    "propulsion",
    "mass",
    "sensors",
    "mesh",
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
  // the place of each row with a place inside: each flap, value and source row
  expect(keys.places.length).toBe(2 + 21 + 3);
  expect(keys.places).toContainEqual({
    thing: "front_foil",
    group: null,
    inside: "flaps.port_half",
  });
  expect(keys.places).toContainEqual({
    thing: "front_foil",
    group: null,
    inside: "flaps.stbd_half",
  });
  expect(keys.places).toContainEqual({
    thing: null,
    group: "values",
    inside: "flap_eta",
  });
  expect(keys.places).toContainEqual({
    thing: null,
    group: "sources",
    inside: "front_strut/front",
  });
  expect(keysOfTree([])).toEqual({ groups: [], gates: [], places: [] });
});

test("the lattice of each part shows for the group Mesh (by its id of the protocol) and for a gate", () => {
  const none = { things: [], inside: null, group: null, gate: null };
  expect(meshShown({ ...none, group: "mesh" })).toBe(true);
  expect(meshShown({ ...none, gate: "normals" })).toBe(true);
  expect(meshShown({ ...none, group: "parts" })).toBe(false);
  expect(meshShown({ ...none, group: "values", inside: "flap_eta" })).toBe(
    false,
  );
  expect(meshShown(things(["front_foil"]))).toBe(false);
  expect(meshShown(none)).toBe(false);
});

test("the mass marks show for the group Mass (by its id of the protocol), not for a thing in it", () => {
  const none = { things: [], inside: null, group: null, gate: null };
  expect(massShown({ ...none, group: "mass" })).toBe(true);
  expect(massShown({ ...none, group: "mesh" })).toBe(false);
  expect(massShown({ ...none, gate: "normals" })).toBe(false);
  expect(massShown(things(["top.body"]))).toBe(false);
  expect(massShown(none)).toBe(false);
});

test("the rows of the block Tree: the icon and the mark of each node, its label, its hover text; a section is a header", () => {
  const rows = rowsOf(minipoc);
  expect(ids(minipoc)).toEqual(
    rows.flatMap(function walk(row): string[] {
      return [row.id, ...row.children.flatMap(walk)];
    }),
  );
  // the two sections are headers; no other row is one
  expect(rows.map((row) => [row.label, row.header, row.icon])).toEqual([
    ["SOURCES", true, "section"],
    ["CRAFT", true, "section"],
  ]);
  const craft = rows[1].children;
  expect(craft.every((row) => !row.header && row.icon === "group")).toBe(true);
  const parts = craft.find((row) => row.id === "parts")!;
  expect(parts).toMatchObject({
    label: "Parts",
    mark: "checked",
    hover: "checked (9)",
  });
  const aft = parts.children.find((row) => row.id === "parts/aft")!;
  expect(aft).toMatchObject({
    label: "aft",
    icon: "piece",
    mark: "checked",
    hover: "checked · piece aft.yaml (4)",
    header: false,
  });
  expect(aft.children.map((row) => [row.label, row.icon])).toContainEqual([
    "rudder_port",
    "strut",
  ]);
  // a row with no mark, no note and no count has no hover text
  const servos = craft.find((row) => row.id === "servos")!;
  expect(servos.children[0]).toEqual({
    id: "servos/flap_port",
    label: "flap_port",
    icon: "servo",
    mark: null,
    hover: null,
    header: false,
    children: [],
  });
  expect(rowsOf([])).toEqual([]);
});
