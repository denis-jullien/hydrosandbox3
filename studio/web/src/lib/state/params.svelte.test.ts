// The changes of the parameters card while a slider moves: at most one change waits for each
// name, and the page sends it when the picture of the change before it came back.
import { expect, test } from "vitest";
import type { PictureMessage } from "#lib/link/protocol.ts";
import { ParamChanges } from "./params.svelte.ts";

const picture = (
  number: number,
  state: PictureMessage["state"],
): PictureMessage => ({
  type: "picture",
  picture: number,
  state,
  cause: "param",
  files: [],
  t_s: 0,
});

function made() {
  const sent: [string, number][] = [];
  const sets: (string | null)[] = [];
  const changes = new ParamChanges((name, value, set) => {
    sent.push([name, value]);
    sets.push(set);
  });
  return { changes, sent, sets };
}

test("the first change goes at once; while it waits, a later value takes the place of the value that waits", () => {
  const { changes, sent } = made();
  changes.picture(picture(1, "complete"));
  expect(changes.waiting).toBe(false);
  changes.change("mass_kg", 13, null);
  expect(sent).toEqual([["mass_kg", 13]]);
  expect(changes.waiting).toBe(true);
  changes.change("mass_kg", 14, null);
  changes.change("mass_kg", 15, null);
  expect(sent).toHaveLength(1);
  // the row shows the value that the person chose, not the older value of the file
  expect(changes.chosen("mass_kg")).toBe(15);
  expect(changes.chosen("twist_deg")).toBe(null);
  // a picture that loads, or the shape of an older picture, sends nothing
  changes.picture(picture(1, "complete"));
  changes.picture(picture(2, "loading"));
  expect(sent).toHaveLength(1);
  // the shape of the picture of the change: the value that waits goes
  changes.picture(picture(2, "shape"));
  expect(sent).toEqual([
    ["mass_kg", 13],
    ["mass_kg", 15],
  ]);
  changes.picture(picture(3, "failed"));
  expect(changes.waiting).toBe(false);
  expect(changes.chosen("mass_kg")).toBe(null);
});

test("a change of another name while one waits is not lost", () => {
  const { changes, sent } = made();
  changes.change("mass_kg", 13, null);
  changes.change("twist_deg", 1, null);
  changes.change("mass_kg", 14, null);
  changes.picture(picture(1, "shape"));
  expect(sent).toEqual([
    ["mass_kg", 13],
    ["twist_deg", 1],
    ["mass_kg", 14],
  ]);
});

test("100 changes with 3 pictures that come back give 4 sends or fewer, and the last send holds the last value", () => {
  const { changes, sent } = made();
  let number = 1;
  changes.picture(picture(number, "complete"));
  for (let k = 0; k < 100; k += 1) {
    changes.change("mass_kg", 9 + k / 10, null);
    if (k === 30 || k === 60 || k === 99) {
      number += 1;
      changes.picture(picture(number, k === 60 ? "failed" : "shape"));
    }
  }
  expect(sent.length).toBeLessThanOrEqual(4);
  expect(sent[sent.length - 1]).toEqual(["mass_kg", 18.9]);
});

test("a new link forgets the change that waits: the server of the link can count its pictures from 1", () => {
  const { changes, sent } = made();
  changes.picture(picture(7, "complete"));
  changes.change("mass_kg", 13, null);
  changes.change("mass_kg", 14, null);
  changes.forget();
  expect(changes.waiting).toBe(false);
  expect(changes.chosen("mass_kg")).toBe(null);
  changes.picture(picture(1, "shape"));
  expect(sent).toEqual([["mass_kg", 13]]);
  changes.change("mass_kg", 15, null);
  expect(sent).toEqual([
    ["mass_kg", 13],
    ["mass_kg", 15],
  ]);
});

test("a change sends the set that the page showed when the person made it", () => {
  const { changes, sent, sets } = made();
  changes.change("mass_kg", 13, null);
  changes.change("mass_kg", 14, "default");
  changes.picture(picture(1, "shape"));
  expect(sent).toEqual([
    ["mass_kg", 13],
    ["mass_kg", 14],
  ]);
  expect(sets).toEqual([null, "default"]);
});

test("a choice of a set drops the values that wait; the wait for the picture stays", () => {
  const { changes, sent } = made();
  changes.picture(picture(1, "complete"));
  changes.change("mass_kg", 13, "default");
  changes.change("mass_kg", 14, "default");
  changes.change("twist_deg", 1, "default");
  changes.drop();
  expect(changes.waiting).toBe(true);
  expect(changes.chosen("mass_kg")).toBe(13); // the value that was sent
  expect(changes.chosen("twist_deg")).toBe(null);
  changes.picture(picture(2, "shape"));
  expect(sent).toEqual([["mass_kg", 13]]);
  expect(changes.waiting).toBe(false);
});
