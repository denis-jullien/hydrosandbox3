import { expect, test } from "vitest";
import type { Check } from "#lib/link/protocol.ts";
import { madeReference, madeSolve } from "#lib/testing/made.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { craftScene } from "#lib/view/sets.ts";
import {
  checksOf,
  displayName,
  formatNumber,
  frameFacts,
  massOf,
  partFacts,
  referenceFacts,
  rowsOfGate,
  tableOfGroup,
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

test("the facts of a frame: parent, kind, pivot and axis in body axes, limits in degrees, signal", () => {
  const rake = minipocScene.frames.find((f) => f.name === "rake_port")!;
  const facts = frameFacts(rake);
  expect(facts.map((f) => [f.name, f.text])).toEqual([
    ["parent", "yaw_port"],
    ["kind", "joint"],
    ["pivot x, y, z (m, body axes)", "0.084641, -0.381541, -0.066301"],
    ["axis x, y, z (body axes)", "0, 1, 0"],
    ["limits", "-4° to 10°"],
    ["signal", "rake_port.angle"],
  ]);
  // the full values are in the title
  expect(facts[2].full).toBe(`${rake.pivot.join(", ")} (m, body axes)`);
  const body = frameFacts(minipocScene.frames[0]);
  expect(body.map((f) => [f.name, f.text])).toEqual([
    ["parent", "none"],
    ["kind", "no joint"],
    ["pivot x, y, z (m, body axes)", "0, 0, 0"],
  ]);
});

test("the facts of a part and of a reference", () => {
  const wing = smallScene.parts.find((p) => p.name === "wing")!;
  expect(partFacts(wing).map((f) => [f.name, f.text])).toEqual([
    ["kind", "foil"],
    ["frame", "rake"],
    ["flap", "flap.angle, eta 0.6 to 1"],
  ]);
  const read = madeReference("hull").message;
  if (read.type !== "reference") throw new Error("no reference");
  expect(referenceFacts(read)).toEqual([
    { name: "file", text: "hull.stl", full: "hull.stl" },
  ]);
  const failed = {
    type: "reference" as const,
    name: "hull",
    file: "hull.stl",
    error: { kind: "Stopped", message: "the job was stopped" },
    t_s: 0,
  };
  expect(referenceFacts(failed).map((f) => f.text)).toEqual([
    "hull.stl",
    "the job was stopped",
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
  expect(checksOf(solve, "wing").map((r) => r.name)).toEqual([
    "normals",
    "ring_aspect",
  ]);
  expect(checksOf(solve, "pod")).toEqual([]);
  expect(rowsOfGate(solve, "normals").map((r) => r.thing)).toEqual([
    "wing",
    "strut",
  ]);
  expect(rowsOfGate(solve, "no_such_gate")).toEqual([]);
  expect(checksOf(null, "wing")).toEqual([]);
  expect(rowsOfGate(null, "normals")).toEqual([]);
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
