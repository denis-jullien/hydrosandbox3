import { expect, test } from "vitest";
import type { Check, TreeNode } from "#lib/link/protocol.ts";
import { madeSolve } from "#lib/testing/made.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { notGood } from "./notgood.ts";

const error = recordedOf("small", "error");

/** The tree of the MiniPOC with a gate row `normals` below Checks: the server gives gate rows
 *  when the mesh is made. */
const tree: TreeNode[] = recordedOf("minipoc", "tree").nodes.map((section) =>
  section.id !== "s/solve"
    ? section
    : {
        ...section,
        children: section.children.map((row) =>
          row.id !== "checks"
            ? row
            : {
                ...row,
                children: [
                  {
                    ...row,
                    id: "checks/normals",
                    label: "normals",
                    icon: "gate",
                    gate: "normals",
                    children: [],
                  },
                ],
              },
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

test("no error and no check that is not good give an empty list", () => {
  expect(notGood(null, null, [], null)).toEqual([]);
  expect(notGood(null, madeSolve([]), tree, 1)).toEqual([]);
  expect(notGood(null, madeSolve([row({}), row({})]), tree, 1)).toEqual([]);
});

/** The tree of the small record after its first `upTo` steps. */
const smallTree = (upTo: number) => recordedOf("small", "tree", upTo).nodes;

test("with no solve of the picture shown, the rows of SOLVE that wait are in the list, each a link to its row", () => {
  const waiting = [
    {
      kind: "row",
      label: "Mesh",
      detail: "",
      thing: null,
      gate: null,
      mark: "busy",
      row: "mesh",
    },
    {
      kind: "row",
      label: "Checks",
      detail: "",
      thing: null,
      gate: null,
      mark: "busy",
      row: "checks",
    },
  ];
  // the first picture of the small craft: no solve yet; Mesh and Checks wait
  expect(notGood(null, null, smallTree(1), 1)).toEqual(waiting);
  // the solve of the picture shown, with all checks good: all good
  expect(notGood(null, madeSolve([row({})], 1), smallTree(1), 1)).toEqual([]);
  // a solve of an older picture: the rows wait again
  expect(notGood(null, madeSolve([row({})], 1), smallTree(2), 2)).toEqual(
    waiting,
  );
  // the error comes first
  expect(
    notGood(error, null, smallTree(2), 2).map((item) => item.kind),
  ).toEqual(["error", "row", "row"]);
  // the MiniPOC also waits for its drag tables: the note of the row is the detail
  const tables = notGood(null, null, tree, 1).find(
    (item) => item.row === "tables",
  );
  expect(tables?.detail).toBe(
    "the drag tables of the store wait for their check",
  );
});

test("the error of the craft file is the first item, with its message and no link", () => {
  const items = notGood(error, madeSolve([]), tree, 1);
  expect(items).toEqual([
    {
      kind: "error",
      label: "InvalidDefinition in small.py line 16",
      detail: error.message,
      thing: null,
      gate: null,
      mark: "fault",
      row: null,
    },
  ]);
  expect(items[0].detail).toContain("axis has 2 items, give 3");
});

test("the checks that are not good come after the error: failed, then waiting, then missing, each in the order of the rows", () => {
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
  expect(items.map((item) => [item.kind, item.label])).toEqual([
    ["error", "InvalidDefinition in small.py line 16"],
    ["check", "normals on front_foil"],
    ["check", "loose"],
    ["check", "normals on rudder_port"],
    ["check", "normals on elevator_port"],
    ["check", "source_position on front_foil"],
  ]);
  // the note of a row: the value, the limit and the message
  expect(items[1].detail).toBe("value 3.5, limit <= 2: 3 normals point in");
  expect(items[2].detail).toBe("value 0.25, limit < 0.1: too loose");
  // a row with no value (one that waits): its message alone
  expect(items[3].detail).toBe("waits for the mesh");
  expect(items[4].detail).toBe("");
  // the thing of a check; its gate when the tree has a row of that gate
  expect(items[1]).toMatchObject({ thing: "front_foil", gate: "normals" });
  expect(items[2]).toMatchObject({ thing: null, gate: null });
  expect(items[5]).toMatchObject({ thing: "front_foil", gate: null });
  // the sign of a check is the mark that the server gives its row
  expect(items.map((item) => item.mark)).toEqual([
    "fault",
    "fault",
    "fault",
    "busy",
    "busy",
    "unchecked",
  ]);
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
    ["normals on rudder_port", "busy", "struts/rudder_port"],
    ["normals on no_such_part", "unchecked", "checks/normals"],
    ["loose on nothing", "unchecked", null],
  ]);
});
