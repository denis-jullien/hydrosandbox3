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
  filterTree,
  findNode,
  groupsInError,
  hoverOf,
  labelOf,
  nodeOfSelection,
  openNodes,
  withReferenceGroups,
} from "./tree.ts";

const record = recorded();
const crafts = record
  .map((r) => r.message)
  .filter((m): m is CraftMessage => m.type === "craft");
const reference = record.find((r) => r.message.type === "reference")!
  .message as ReferenceMessage;
const mistake = recordedCraft("mistake_key");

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
    icon: "cad_group",
    mark: null,
    inside: null,
    group: null,
    gate: null,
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
  expect(bad.state).toBe("error");
  expect(bad.note).toBe("the file has no triangle");
  expect(bad.children).toEqual([]);
  expect(at(broken, "references").state).toBe("error");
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

test("a reference read in this session is good at once; one of an earlier session keeps the state of the craft", () => {
  const tree = crafts[0].tree; // the reference waits for its job
  const group = (nodes: TreeNode[]) => at(nodes, "references");
  expect(group(tree).state).toBe("waiting");
  const read = (current: boolean) =>
    new Map<string, ReferenceData>([
      ["planform", { message: reference, arrays: null, current }],
    ]);
  expect([group(tree).mark, group(tree).children[0].mark]).toEqual([
    "busy",
    "busy",
  ]);
  const now = group(withReferenceGroups(tree, read(true)));
  expect([now.state, now.children[0].state]).toEqual(["good", "good"]);
  // the marks of the recorded message: the reference is read, nothing waits
  expect(reference.marks).toEqual({
    "references/planform": null,
    references: null,
  });
  expect([now.mark, now.children[0].mark]).toEqual([null, null]);
  const before = group(withReferenceGroups(tree, read(false)));
  expect([before.state, before.children[0].state]).toEqual([
    "waiting",
    "waiting",
  ]);
  expect([before.mark, before.children[0].mark]).toEqual(["busy", "busy"]);
  expect(before.children[0].children).toHaveLength(1); // its groups are still listed
  // a stopped read is missing, as in the tree of the server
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
  expect([gone.state, gone.children[0].state]).toEqual(["missing", "missing"]);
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

test("the groups in error are found at any depth", () => {
  expect(groupsInError(mistake.craft.tree)).toEqual(["parts"]);
  expect(groupsInError(crafts[1].tree)).toEqual([]);
  // a row in error is not a group
  const row = mapped(crafts[1].tree, (n) =>
    n.id === "references/planform" ? { ...n, state: "error" as const } : n,
  );
  expect(groupsInError(row)).toEqual([]);
});

test("the node of the selection: the clicked node when it holds the thing, else the first node of the thing", () => {
  const tree = crafts[1].tree;
  expect(nodeOfSelection(tree, ["rudder_port"], null)).toBe(
    "parts/aft/rudder_port",
  );
  // a flap row holds its foil
  expect(
    nodeOfSelection(
      tree,
      ["front_foil"],
      "parts/front_foil/flaps/front_flap_port",
    ),
  ).toBe("parts/front_foil/flaps/front_flap_port");
  expect(nodeOfSelection(tree, ["front_foil"], null)).toBe("parts/front_foil");
  expect(nodeOfSelection(tree, ["rudder_port"], "parts/front_foil")).toBe(
    "parts/aft/rudder_port",
  );
  expect(nodeOfSelection(tree, ["frames.rake_port"], null)).toBe(
    "joints/rake_port",
  );
  expect(nodeOfSelection(tree, [], "parts/front_foil")).toBe(null);
});
