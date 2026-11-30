import { expect, test } from "vitest";
import type { Check, CraftMessage } from "#lib/link/protocol.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { notGood } from "./notgood.ts";

const minipoc = recordedCraft("minipoc").craft;
const mistake = recordedCraft("mistake_key").craft;

/** The mark that the server gives a row of each state (`MARK_OF_STATE` of craft.py): the
 *  made rows agree with what the server can send. */
const MARK_OF: Record<Check["state"], Check["mark"]> = {
  good: "checked",
  error: "fault",
  waiting: "busy",
  missing: "unchecked",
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

test("no craft and a craft whose checks are all good give an empty list", () => {
  expect(notGood(null)).toEqual([]);
  expect(minipoc.checks.length).toBe(65);
  expect(notGood(minipoc)).toEqual([]);
});

test("an error of the text is the first item, with its message and its error", () => {
  const items = notGood(mistake);
  const error = mistake.errors[0];
  expect(items[0]).toEqual({
    kind: "error",
    label: "UnknownKey in mistake_key.yaml line 8",
    detail: error.message,
    thing: null,
    gate: null,
    error,
    mark: "fault",
    row: null,
  });
  expect(items[0].detail).toContain("Did you mean `symmetric`?");
});

test("the checks that are not good come after the errors: failed, then waiting, then missing, each in the order of the rows", () => {
  const craft: CraftMessage = {
    ...minipoc,
    errors: [mistake.errors[0]],
    checks: [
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
    ],
  };
  const items = notGood(craft);
  expect(items.map((item) => [item.kind, item.label])).toEqual([
    ["error", "UnknownKey in mistake_key.yaml line 8"],
    ["check", "normals on front_foil"],
    ["check", "loose"],
    ["check", "normals on rudder_port"],
    ["check", "normals on elevator_port"],
    ["check", "source_position on front_foil"],
  ]);
  // the note of the rows of step 1: the value, the limit and the message
  expect(items[1].detail).toBe("value 3.5, limit <= 2: 3 normals point in");
  expect(items[2].detail).toBe("value 0.25, limit < 0.1: too loose");
  // a row with no value (one that waits): its message alone
  expect(items[3].detail).toBe("waits for the mesh");
  expect(items[4].detail).toBe("");
  // the thing of a check; its gate when the tree has a row of that gate
  expect(items[1]).toMatchObject({
    thing: "front_foil",
    gate: "normals",
    error: null,
  });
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
  const craft: CraftMessage = {
    ...minipoc,
    checks: [
      row({ state: "waiting", value: null, thing: "rudder_port" }),
      row({ state: "error", thing: null }),
      row({ name: "loose", state: "error", thing: null }),
      row({ state: "missing", thing: "no_such_part" }),
      row({ name: "loose", state: "missing", thing: "nothing" }),
    ],
  };
  // the page reads the mark of the row: a mark that is not that of the state shows as it is
  craft.checks[1] = { ...craft.checks[1], mark: "busy" };
  const items = notGood(craft);
  expect(items.map((item) => [item.label, item.mark, item.row])).toEqual([
    ["normals", "busy", "mesh/normals"],
    ["loose", "fault", null],
    ["normals on rudder_port", "busy", "parts/aft/rudder_port"],
    ["normals on no_such_part", "unchecked", "mesh/normals"],
    ["loose on nothing", "unchecked", null],
  ]);
});
