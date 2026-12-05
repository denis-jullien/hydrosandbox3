import { expect, test } from "vitest";
import type { Check, TreeNode } from "#lib/link/protocol.ts";
import { madeSolve } from "#lib/testing/made.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { chipOf, notGood } from "./notgood.ts";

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

test("no error and no check that is not good give an empty list: the chip says all good", () => {
  expect(notGood(null, null, [], null)).toEqual([]);
  expect(notGood(null, madeSolve([]), tree, 1)).toEqual([]);
  expect(notGood(null, madeSolve([row({}), row({})]), tree, 1)).toEqual([]);
  expect(chipOf([])).toBe(null);
});

/** The tree of the small record after its first `upTo` steps. */
const smallTree = (upTo: number) => recordedOf("small", "tree", upTo).nodes;

test("with no solve of the picture shown, the rows of SOLVE that wait are in the list after the bad items, each a link to its row; they are not counted: the chip says checking", () => {
  const waiting = [
    { label: "Mesh", detail: "", mark: "busy", row: "mesh", waits: true },
    { label: "Checks", detail: "", mark: "busy", row: "checks", waits: true },
  ];
  // the first picture of the small craft: no solve yet; Mesh and Checks wait
  expect(notGood(null, null, smallTree(1), 1)).toEqual(waiting);
  expect(chipOf(notGood(null, null, smallTree(1), 1))).toEqual({
    sign: "busy",
    words: "checking",
  });
  // the solve of the picture shown, with all checks good: all good
  expect(notGood(null, madeSolve([row({})], 1), smallTree(1), 1)).toEqual([]);
  // a solve of an older picture: the rows wait again
  expect(notGood(null, madeSolve([row({})], 1), smallTree(2), 2)).toEqual(
    waiting,
  );
  // the error comes first and is counted; the chip keeps the busy sign while rows wait
  const items = notGood(error, null, smallTree(2), 2);
  expect(items.map((item) => [item.label, item.waits])).toEqual([
    ["InvalidDefinition in small.py line 16", false],
    ["Mesh", true],
    ["Checks", true],
  ]);
  expect(chipOf(items)).toEqual({ sign: "busy", words: "1 not good" });
  // the MiniPOC also waits for its drag tables: the note of the row is the detail
  const tables = notGood(null, null, tree, 1).find(
    (item) => item.row === "tables",
  );
  expect(tables?.detail).toBe(
    "the drag tables of the store wait for their check",
  );
});

test("a SOLVE row in the state error or missing is bad: it is counted, before the rows that wait", () => {
  const nodes = smallTree(1).map((section) =>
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
  const items = notGood(null, null, nodes, 1);
  expect(items.map((item) => [item.label, item.waits])).toEqual([
    ["Checks", false],
    ["Mesh", true],
  ]);
  expect(chipOf(items)).toEqual({ sign: "busy", words: "1 not good" });
  // with the solve of the picture shown no SOLVE row is in the list
  expect(notGood(null, madeSolve([], 1), nodes, 1)).toEqual([]);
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
