import { expect, test } from "vitest";
import type {
  CraftMessage,
  ReferenceMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  ancestorsOf,
  filterTree,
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
  children,
});

/** The ids of the nodes of `nodes`, depth first. */
const ids = (nodes: TreeNode[]): string[] =>
  nodes.flatMap((n) => [n.id, ...ids(n.children)]);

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
  expect(kept).toContain("parts/aft/rudder_port");
  expect(kept).toContain("frames/rake_port/rudder_port");
  expect(kept).not.toContain("parts/front_foil");
  expect(kept).toContain("values/y_rudder_m");
  expect(kept).not.toContain("values/beam_m");
  expect(kept).not.toContain("sources");
});

test("the groups of a reference are nodes under its file after its message", () => {
  const tree = crafts[1].tree;
  const before = tree.find((n) => n.id === "references")!;
  expect(before.children[0].children).toEqual([]);
  const references = new Map<string, ReferenceData>([
    ["planform", { message: reference, arrays: null, current: true }],
  ]);
  const after = withReferenceGroups(tree, references);
  const file = after.find((n) => n.id === "references")!.children[0];
  expect(file.thing).toBe("references.planform");
  expect(file.children.map((n) => n.label)).toEqual(["front_foil_planform"]);
  expect(file.children[0]).toMatchObject({
    id: "references/planform/front_foil_planform",
    state: "good",
    count: 4, // its triangles
    thing: "references.planform",
  });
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
  };
  const bad = withReferenceGroups(
    tree,
    new Map([["planform", { message: failed, arrays: null, current: true }]]),
  ).find((n) => n.id === "references")!.children[0];
  expect(bad.state).toBe("error");
  expect(bad.note).toBe("the file has no triangle");
  expect(bad.children).toEqual([]);
});

test("a reference read in this session is good at once; one of an earlier session keeps the state of the craft", () => {
  const tree = crafts[0].tree; // the reference waits for its job
  const step = (nodes: TreeNode[]) => nodes.find((n) => n.id === "references")!;
  expect(step(tree).state).toBe("waiting");
  const read = (current: boolean) =>
    new Map<string, ReferenceData>([
      ["planform", { message: reference, arrays: null, current }],
    ]);
  const now = step(withReferenceGroups(tree, read(true)));
  expect([now.state, now.children[0].state]).toEqual(["good", "good"]);
  const before = step(withReferenceGroups(tree, read(false)));
  expect([before.state, before.children[0].state]).toEqual([
    "waiting",
    "waiting",
  ]);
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
  };
  const gone = step(
    withReferenceGroups(
      tree,
      new Map([
        ["planform", { message: stopped, arrays: null, current: true }],
      ]),
    ),
  );
  expect([gone.state, gone.children[0].state]).toEqual(["missing", "missing"]);
});

test("the ancestors of a node, the outermost first", () => {
  const tree = crafts[1].tree;
  expect(ancestorsOf(tree, "parts/aft/rudder_port")).toEqual([
    "parts",
    "parts/aft",
  ]);
  expect(ancestorsOf(tree, "parts")).toEqual([]);
  expect(ancestorsOf(tree, "no/such/node")).toEqual([]);
});

test("a step with an error is open; a good step is closed", () => {
  // on the recorded session: the craft builds, so Parts is open at the first open
  const first = openNodes(null, null, crafts[0].tree, true);
  expect([...first]).toEqual(["parts"]);
  // a craft that does not build: no step opens but those with an error
  expect([...openNodes(null, null, crafts[0].tree, false)]).toEqual([]);
  const withError = crafts[1].tree.map((n) =>
    n.id === "values" ? { ...n, state: "error" as const } : n,
  );
  const start = openNodes(null, null, withError, true);
  expect(start.has("values")).toBe(true);
  expect(start.has("sources")).toBe(false);
  // a new craft: the open nodes stay by id, a person's close stays, a new error opens
  const closed = new Set(["frames/body"]); // the person closed Parts and opened a frame
  const next = openNodes(closed, crafts[1].tree, withError, true, true);
  expect([...next].sort()).toEqual(["frames/body", "values"]);
  // the same error again does not open it again
  expect([...openNodes(new Set(), withError, withError, true, true)]).toEqual(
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

test("a step shows its state as a sign and a word, and its count", () => {
  const parts = crafts[1].tree.find((n) => n.id === "parts")!;
  expect(labelOf(parts, true)).toBe("✓ Parts: good, 7");
  const checks = crafts[0].tree.find((n) => n.id === "checks")!;
  expect(labelOf(checks, true)).toBe(
    "◷ Checks: waiting, 60 · 56 good, 0 failed, 4 waiting",
  );
  const mesh = crafts[1].tree.find((n) => n.id === "mesh")!;
  expect(labelOf(mesh, true)).toBe("✓ Mesh: good · the plan of the `mesh` key");
  // a node under a step: its note; a sign and a word only when it is not good
  const aft = parts.children.find((n) => n.id === "parts/aft")!;
  expect(labelOf(aft, false)).toBe("aft (4) · piece aft.yaml");
  const waiting = crafts[0].tree.find((n) => n.id === "references")!
    .children[0];
  // the sign and the state word come before the note, as for a step
  expect(labelOf(waiting, false)).toBe("◷ planform: waiting · planform.stl");
});

test("the node of the selection: the clicked node when it holds the thing, else the first node of the thing", () => {
  const tree = crafts[1].tree;
  expect(nodeOfSelection(tree, ["rudder_port"], null)).toBe(
    "parts/aft/rudder_port",
  );
  expect(
    nodeOfSelection(tree, ["rudder_port"], "frames/rake_port/rudder_port"),
  ).toBe("frames/rake_port/rudder_port");
  expect(nodeOfSelection(tree, ["rudder_port"], "parts/front_foil")).toBe(
    "parts/aft/rudder_port",
  );
  expect(nodeOfSelection(tree, [], "parts/front_foil")).toBe(null);
});
