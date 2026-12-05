import { expect, test } from "vitest";
import type { Check } from "#lib/link/protocol.ts";
import { madeReference, madeSolve } from "#lib/testing/made.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { craftScene } from "#lib/view/sets.ts";
import {
  checksOf,
  displayName,
  formatNumber,
  massOf,
  meshChecks,
  meshWords,
  referenceFacts,
  rowsOfGate,
  tableOfGroup,
  warningsOf,
} from "./thing.ts";

const small = recordedOf("small", "craft");
const smallTree = recordedOf("small", "tree").nodes;
const smallScene = craftScene(recordedOf("small", "scene"));
const minipocTree = recordedOf("minipoc", "tree").nodes;
const minipocScene = craftScene(recordedOf("minipoc", "scene"));

/** A check row of the gate `name` on `thing`. */
const check = (name: string, thing: string | null): Check => ({
  name,
  state: "good",
  mark: "checked",
  value: 1,
  limit: "> 0",
  thing,
  message: null,
});

test("a number on the screen: 6 significant digits at most, no digit made up, the unit", () => {
  expect(formatNumber(0.38154099999999996, "m")).toBe("0.381541 m");
  expect(formatNumber(-0.766815, "m")).toBe("-0.766815 m");
  expect(formatNumber(0.05, "m")).toBe("0.05 m");
  expect(formatNumber(0, "m")).toBe("0 m");
  expect(formatNumber(-19.999999999999996, "°")).toBe("-20°");
  expect(formatNumber(1234567, "")).toBe("1.23457e+6");
  expect(formatNumber(3)).toBe("3");
});

test("the facts of the read of a reference: its notes, or the error of the read (the file is a row of the thing)", () => {
  const read = madeReference("hull").message;
  if (read.type !== "reference" || "error" in read)
    throw new Error("no reference");
  expect(referenceFacts(read)).toEqual([]);
  expect(referenceFacts({ ...read, notes: ["2 shells are open"] })).toEqual([
    { name: "note", text: "2 shells are open" },
  ]);
  const failed = {
    type: "reference" as const,
    name: "hull",
    file: "hull.stl",
    error: { kind: "Stopped", message: "the job was stopped" },
    t_s: 0,
  };
  expect(referenceFacts(failed)).toEqual([
    { name: "error", text: "the job was stopped" },
  ]);
});

test("the name of a thing on the screen with no row: its key with no prefix", () => {
  expect(displayName("frames.rake_port")).toBe("rake_port");
  expect(displayName("references.hull")).toBe("hull");
  expect(displayName("flaps.flap")).toBe("flap");
  expect(displayName("actuators.rake")).toBe("rake");
  expect(displayName("files.assets/front.foil")).toBe("assets/front.foil");
  expect(displayName("rudder_port")).toBe("rudder_port");
  expect(displayName("body")).toBe("body");
});

test("the checks of a thing and the rows of a gate come from the solve; none before it", () => {
  const solve = madeSolve([
    check("normals", "wing"),
    check("normals", "strut"),
    check("ring_aspect", "wing"),
  ]);
  expect(checksOf(solve, "wing", 1).map((r) => r.name)).toEqual([
    "normals",
    "ring_aspect",
  ]);
  expect(checksOf(solve, "pod", 1)).toEqual([]);
  expect(rowsOfGate(solve, "normals", 1).map((r) => r.thing)).toEqual([
    "wing",
    "strut",
  ]);
  expect(rowsOfGate(solve, "no_such_gate", 1)).toEqual([]);
  expect(checksOf(null, "wing", 1)).toEqual([]);
  expect(rowsOfGate(null, "normals", 1)).toEqual([]);
  expect(meshChecks(solve, 1)).toHaveLength(3);
});

test("the checks and the warnings of a solve of an older picture than the craft shown are old", () => {
  const solve = recordedOf("small", "solve", 1);
  expect(checksOf(solve, "wing", 1).every((r) => r.state === "good")).toBe(
    true,
  );
  const old = checksOf(solve, "wing", 2);
  expect(old.map((r) => r.state)).toEqual(old.map(() => "old"));
  expect(rowsOfGate(solve, "normals", 2)[0].state).toBe("old");
  expect(meshChecks(solve, 2)[0].state).toBe("old");
  // the warning of the strut stay: its text, and "old:" before it when it is old
  const [warning] = warningsOf(solve, "stay", 1);
  expect(warning).toMatch(/^strut 'stay': the last end is/);
  expect(warningsOf(solve, "stay", 2)).toEqual([`old: ${warning}`]);
  expect(warningsOf(solve, "wing", 1)).toEqual([]);
  expect(warningsOf(null, "stay", 1)).toEqual([]);
});

test("the words of the state of the mesh: current with its count, waiting with what changed, failed with the message, old", () => {
  const current = recordedOf("small", "solve", 1);
  expect(meshWords(null, 1)).toEqual({
    state: "waiting",
    text: "the mesh waits for its job",
  });
  expect(meshWords(current, 1)).toEqual({
    state: "good",
    text: "the mesh is current: 25 of 25 checks good",
  });
  expect(meshWords(current, 2)).toEqual({
    state: "old",
    text: "old: the mesh of an earlier picture",
  });
  const waits = {
    ...current,
    mesh: { state: "waiting" as const, changed: ["shape"], message: null },
  };
  expect(meshWords(waits, 1)).toEqual({
    state: "waiting",
    text: "the mesh waits for its job (changed: shape)",
  });
  const failed = {
    ...current,
    mesh: { state: "failed" as const, changed: [], message: "too far" },
  };
  expect(meshWords(failed, 1)).toEqual({
    state: "error",
    text: "the mesh failed: too far",
  });
  const bad = {
    ...current,
    checks: [{ ...current.checks[0], state: "error" as const }],
  };
  expect(meshWords(bad, 1).state).toBe("error");
});

test("the table of Foils of the MiniPOC: one row for each foil (not for a flap), with its kind of row and the frame of the scene", () => {
  const rows = tableOfGroup(minipocTree, minipocScene, "foils");
  expect(rows.map((r) => [r.name, r.kind, r.frame])).toEqual([
    ["front_foil", "foil", "body"],
    ["elevator_stbd", "foil", "rake_stbd"],
    ["elevator_port", "foil", "rake_port"],
  ]);
  // each row is the row of the tree: its id selects it, its mark is the mark of the server
  expect(rows[0]).toEqual({
    id: "foils/front_foil",
    name: "front_foil",
    kind: "foil",
    frame: "body",
    mark: null,
  });
  // with no scene: no frame
  expect(tableOfGroup(minipocTree, null, "foils")[1].frame).toBe(null);
  expect(tableOfGroup(minipocTree, null, "no_such_group")).toEqual([]);
});

test("the table of Mass, Propulsion and Sensors: the frame of a point mass, a propeller and a radar", () => {
  expect(
    tableOfGroup(smallTree, smallScene, "mass").map((r) => [r.name, r.frame]),
  ).toEqual([
    ["body", null],
    ["ballast", "body"],
  ]);
  expect(
    tableOfGroup(smallTree, smallScene, "propulsion").map((r) => r.frame),
  ).toEqual(["body"]);
  expect(
    tableOfGroup(smallTree, smallScene, "sensors").map((r) => r.frame),
  ).toEqual(["body"]);
});

test("the mass on the frame of a part, as links to the rows of the mass items; none on a frame with no point mass, none with no scene", () => {
  // the pod moves with the body, as the point mass `ballast`
  expect(massOf(smallTree, smallScene, "pod")).toEqual([
    { id: "mass/ballast", name: "ballast", kind: "point_mass" },
  ]);
  expect(massOf(smallTree, smallScene, "wing")).toEqual([]); // the frame rake
  expect(massOf(smallTree, null, "pod")).toEqual([]);
  // a thing that is not a part of the scene: none
  expect(massOf(smallTree, smallScene, "frames.rake")).toEqual([]);
  expect(small.things.ballast.kind).toBe("point_mass");
});
