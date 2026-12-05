import { expect, test } from "vitest";
import type {
  Check,
  SolveMessage,
  TreeMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import { madeSolve } from "#lib/testing/made.ts";
import { recordedOf, recordedStep } from "#lib/testing/record.ts";
import { chipOf, notGood } from "./notgood.ts";

const error = recordedOf("small", "error");

/** The tree of the MiniPOC (its gate rows below Checks are there: the record has its mesh)
 *  with the row of the drag tables good, as with a store folder that keeps each table. */
const tree: TreeNode[] = recordedOf("minipoc", "tree").nodes.map((section) =>
  section.id !== "s/solve"
    ? section
    : {
        ...section,
        children: section.children.map((row) =>
          row.id !== "tables"
            ? row
            : { ...row, state: "good" as const, mark: null, note: null },
        ),
      },
);

/** The mark that the server gives a row of each state: the made rows agree with what the
 *  server can send. */
const MARK_OF: Record<Check["state"], Check["mark"]> = {
  good: "checked",
  error: "fault",
  waiting: "busy",
  missing: "unchecked",
  old: "unchecked",
};

const row = (change: Partial<Omit<Check, "mark">>): Check => {
  const state = change.state ?? "good";
  return {
    name: "normals",
    state,
    mark: MARK_OF[state],
    value: 1,
    limit: "<= 2",
    thing: "front_foil",
    message: "the normals are good",
    ...change,
  };
};

test("no error and no check that is not good give an empty list: the chip says all good", () => {
  expect(notGood(null, null, [], null)).toEqual([]);
  expect(notGood(null, madeSolve([]), tree, 1)).toEqual([]);
  expect(notGood(null, madeSolve([row({}), row({})]), tree, 1)).toEqual([]);
  expect(chipOf([])).toBe(null);
});

/** The first tree of the picture of the twist of the small record (step 5): its mesh waits. */
const waitingTree = recordedStep("small", 5).find(
  (r) => r.message.type === "tree",
)!.message as TreeMessage;

test("with no solve of the picture shown, or one whose mesh waits, the rows of SOLVE that wait are in the list after the bad items, each a link to its row; they are not counted: the chip says checking", () => {
  const nodes = waitingTree.nodes;
  const waiting = [
    {
      label: "Mesh",
      detail: "the mesh waits for its job (changed: shape)",
      mark: "busy",
      row: "mesh",
      waits: true,
      warning: false,
    },
    {
      label: "Checks",
      detail: "",
      mark: "busy",
      row: "checks",
      waits: true,
      warning: false,
    },
  ];
  expect(notGood(null, null, nodes, 5)).toEqual(waiting);
  expect(chipOf(notGood(null, null, nodes, 5))).toEqual({
    sign: "busy",
    words: "checking",
  });
  // the solve of the picture shown whose mesh waits: the rows still say the state
  const waits = recordedStep("small", 5).find(
    (r) => r.message.type === "solve",
  )!.message as SolveMessage;
  expect(waits.mesh.state).toBe("waiting");
  expect(notGood(null, waits, nodes, 5)).toEqual(waiting);
  // the solve of the picture shown, with all checks good: all good
  expect(notGood(null, madeSolve([row({})], 5), nodes, 5)).toEqual([]);
  // a solve of an older picture: the rows wait again
  expect(notGood(null, madeSolve([row({})], 4), nodes, 5)).toEqual(waiting);
  // the error comes first and is counted; the chip keeps the busy sign while rows wait
  const items = notGood(error, null, nodes, 5);
  expect(items.map((item) => [item.label, item.waits])).toEqual([
    ["InvalidDefinition in small.py line 16", false],
    ["Mesh", true],
    ["Checks", true],
  ]);
  expect(chipOf(items)).toEqual({ sign: "busy", words: "1 not good" });
});

test("a SOLVE row in the state error or missing is bad: it is counted, before the rows that wait", () => {
  const nodes = waitingTree.nodes.map((section) =>
    section.id !== "s/solve"
      ? section
      : {
          ...section,
          children: section.children.map((node) =>
            node.id === "checks"
              ? {
                  ...node,
                  state: "missing" as const,
                  mark: "unchecked" as const,
                }
              : node,
          ),
        },
  );
  const items = notGood(null, null, nodes, 5);
  expect(items.map((item) => [item.label, item.waits])).toEqual([
    ["Checks", false],
    ["Mesh", true],
  ]);
  expect(chipOf(items)).toEqual({ sign: "busy", words: "1 not good" });
  // with the solve of the picture shown, Mesh and Checks say what its checks say
  expect(notGood(null, madeSolve([], 5), nodes, 5)).toEqual([]);
});

/** `nodes` with the row Mesh as the server sends it for `state` and `mark`. */
const withMeshRow = (
  nodes: TreeNode[],
  state: TreeNode["state"],
  mark: TreeNode["mark"],
): TreeNode[] =>
  nodes.map((section) =>
    section.id !== "s/solve"
      ? section
      : {
          ...section,
          children: section.children.map((node) =>
            node.id === "mesh" ? { ...node, state, mark } : node,
          ),
        },
  );

test("the solve says the state: a warning has the sign ⚠ and its thing and is not counted; drag tables that are not looked for and a stopped mesh are warnings; a failed mesh is bad", () => {
  // the small record: all checks good, one junction warning on the strut stay
  const solve = recordedOf("small", "solve", 1);
  const small = recordedOf("small", "tree", 1).nodes;
  const items = notGood(null, solve, small, 1);
  expect(items).toEqual([
    {
      label: "warning on stay",
      detail: solve.warnings[0].text,
      mark: null,
      row: "struts/stay",
      waits: false,
      warning: true,
    },
  ]);
  expect(chipOf(items)).toEqual({ sign: "warning", words: "1 warning" });
  // the MiniPOC with no store folder: its drag tables are not looked for: a warning of the
  // solve (its row keeps the hollow ring), not counted
  const minipoc = notGood(
    null,
    recordedOf("minipoc", "solve"),
    recordedOf("minipoc", "tree").nodes,
    1,
  );
  expect(minipoc.map((item) => [item.label, item.mark, item.warning])).toEqual([
    ["warning on solve", null, true],
  ]);
  expect(minipoc[0].detail).toBe(
    "no store folder: give a store folder (--kept FOLDER) to look for the kept drag tables",
  );
  expect(chipOf(minipoc)).toEqual({ sign: "warning", words: "1 warning" });
  // a mesh that failed: one item with the message of the core, a link to the row Mesh
  const failed = {
    ...solve,
    mesh: {
      state: "failed" as const,
      changed: [],
      message: "a declared end is far",
    },
    checks: [],
    warnings: [],
  };
  // a mesh that the person stopped: the row Mesh has no fault; the warning of the solve
  const message = "the mesh was stopped: the next change makes it again";
  const stopped = notGood(
    null,
    {
      ...failed,
      mesh: { ...failed.mesh, message },
      warnings: [{ thing: "solve", text: message }],
    },
    withMeshRow(small, "missing", "unchecked"),
    1,
  );
  expect(stopped.map((item) => [item.label, item.warning])).toEqual([
    ["warning on solve", true],
  ]);
  expect(chipOf(stopped)).toEqual({ sign: "warning", words: "1 warning" });
  expect(
    notGood(null, failed, withMeshRow(small, "error", "fault"), 1),
  ).toEqual([
    {
      label: "Mesh",
      detail: "a declared end is far",
      mark: "fault",
      row: "mesh",
      waits: false,
      warning: false,
    },
  ]);
  // the checks and the warnings of a solve of an older picture are not in the list
  expect(notGood(null, solve, small, 2).some((item) => item.warning)).toBe(
    false,
  );
});

test("the error of the craft file is the first item, with its message and no link", () => {
  const items = notGood(error, madeSolve([]), tree, 1);
  expect(items).toEqual([
    {
      label: "InvalidDefinition in small.py line 16",
      detail: error.message,
      mark: "fault",
      row: null,
      waits: false,
      warning: false,
    },
  ]);
  expect(items[0].detail).toContain("axis has 2 items, give 3");
  expect(chipOf(items)).toEqual({ sign: "fault", words: "1 not good" });
});

test("the checks that are not good come after the error: failed, then missing, then waiting, each in the order of the rows", () => {
  const solve = madeSolve([
    row({
      name: "source_position",
      state: "missing",
      value: null,
      message: "no source",
    }),
    row({
      state: "waiting",
      value: null,
      thing: "rudder_port",
      message: "waits for the mesh",
    }),
    row({ state: "good" }),
    row({ state: "error", value: 3.5, message: "3 normals point in" }),
    row({
      name: "loose",
      state: "error",
      value: 0.25,
      limit: "< 0.1",
      thing: null,
      message: "too loose",
    }),
    row({
      state: "waiting",
      value: null,
      thing: "elevator_port",
      message: null,
    }),
  ]);
  const items = notGood(error, solve, tree, 1);
  expect(items.map((item) => [item.label, item.waits])).toEqual([
    ["InvalidDefinition in small.py line 16", false],
    ["normals on front_foil", false],
    ["loose", false],
    ["source_position on front_foil", false],
    ["normals on rudder_port", true],
    ["normals on elevator_port", true],
  ]);
  // the note of a row: the value, the limit and the message
  expect(items[1].detail).toBe("value 3.5, limit <= 2: 3 normals point in");
  expect(items[2].detail).toBe("value 0.25, limit < 0.1: too loose");
  // a row with no value (one that waits): its message alone
  expect(items[4].detail).toBe("waits for the mesh");
  expect(items[5].detail).toBe("");
  // the link of a check: the row of its thing, else of its gate
  expect(items[1].row).toBe("foils/front_foil");
  expect(items[2].row).toBe(null);
  // the sign of a check is the mark that the server gives its row
  expect(items.map((item) => item.mark)).toEqual([
    "fault",
    "fault",
    "fault",
    "unchecked",
    "busy",
    "busy",
  ]);
  // the count has the error, the failed and the missing checks; two checks wait
  expect(chipOf(items)).toEqual({ sign: "busy", words: "4 not good" });
});

test("the mark of a check is the mark of its row; the row of the tree is the row of its thing, else of its gate, else null", () => {
  const checks = [
    row({ state: "waiting", value: null, thing: "rudder_port" }),
    { ...row({ state: "error", thing: null }), mark: "busy" as const },
    row({ name: "loose", state: "error", thing: null }),
    row({ state: "missing", thing: "no_such_part" }),
    row({ name: "loose", state: "missing", thing: "nothing" }),
  ];
  // the page reads the mark of the row: a mark that is not that of the state shows as it is
  const items = notGood(null, madeSolve(checks), tree, 1);
  expect(items.map((item) => [item.label, item.mark, item.row])).toEqual([
    ["normals", "busy", "checks/normals"],
    ["loose", "fault", null],
    ["normals on no_such_part", "unchecked", "checks/normals"],
    ["loose on nothing", "unchecked", null],
    ["normals on rudder_port", "busy", "struts/rudder_port"],
  ]);
});
