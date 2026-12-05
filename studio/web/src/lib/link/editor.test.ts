import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";
import { recordedOf } from "#lib/testing/record.ts";
import { lineOf, revealOf, selectedOf } from "./editor.ts";

const craft = recordedOf("small", "craft", 1);
const info = recordedOf("small", "session", 1);
/** The text of the craft file of the record small. */
const text = readFileSync(
  join(
    dirname(fileURLToPath(import.meta.url)),
    "../../../../server/tests/data/small/small.py",
  ),
  "utf-8",
);
/** The text of the line `line` (from 1) of the craft file of the record small. */
const textOf = (line: number) => text.split("\n")[line - 1];

/** A selection of `things` from `from`, with the place `inside`. */
const picked = (
  things: string[],
  from: "view" | "tree" | "editor" = "tree",
  inside: string | null = null,
) => ({ things, from, inside });

test("lineOf: the line of wing holds its declaration in the craft file", () => {
  const line = lineOf(craft.things, ["wing"]);
  expect(line).toBe(18);
  expect(textOf(line!)).toContain("wing = hs.Foil(");
});

test("lineOf: the line of the first key that has one; null with no such key", () => {
  const stay = craft.things.stay.line;
  // a file thing has no line, a key that the craft does not have is skipped
  expect(craft.things["files.hull.stl"].line).toBeNull();
  expect(lineOf(craft.things, ["files.hull.stl", "gone", "stay"])).toBe(stay);
  expect(lineOf(craft.things, ["files.hull.stl"])).toBeNull();
  expect(lineOf(craft.things, [])).toBeNull();
});

test("revealOf: a pick of wing in the tree or in the view gives its file, its line and the code of the craft", () => {
  for (const from of ["tree", "view"] as const)
    expect(revealOf(craft, info, picked(["wing"], from))).toEqual({
      file: "small.py",
      line: 18,
      code: craft.code,
    });
});

test("revealOf: the place inside (a flap row) gives the line of the flap", () => {
  expect(revealOf(craft, info, picked(["wing"], "tree", "flaps.flap"))).toEqual(
    { file: "small.py", line: 17, code: craft.code },
  );
  expect(textOf(17)).toContain('flap = hs.Flap("flap"');
});

test("revealOf: of two things, the line of the first that has one", () => {
  expect(revealOf(craft, info, picked(["files.hull.stl", "stay"]))?.line).toBe(
    28,
  );
  expect(revealOf(craft, info, picked(["stay", "wing"]))?.line).toBe(28);
});

test("revealOf: null for a selection of the editor, a thing with no line, a group, no craft or no session", () => {
  expect(revealOf(craft, info, picked(["wing"], "editor"))).toBeNull();
  expect(revealOf(craft, info, picked(["files.hull.stl"]))).toBeNull();
  // a group or a gate selects no thing
  expect(revealOf(craft, info, picked([]))).toBeNull();
  expect(revealOf(craft, info, picked([], "tree", "mass_kg"))).toBeNull();
  expect(revealOf(null, info, picked(["wing"]))).toBeNull();
  expect(revealOf(craft, null, picked(["wing"]))).toBeNull();
});

test("selectedOf: the keys that the craft has, in their order; no craft gives none", () => {
  expect(selectedOf(craft, ["no_such", "stay", "wing"])).toEqual([
    "stay",
    "wing",
  ]);
  expect(selectedOf(craft, ["no_such"])).toEqual([]);
  expect(selectedOf(null, ["wing"])).toEqual([]);
});

test("selectedOf: a name of every object is not a thing of the craft", () => {
  expect(
    selectedOf(craft, ["constructor", "toString", "__proto__", "wing"]),
  ).toEqual(["wing"]);
});
