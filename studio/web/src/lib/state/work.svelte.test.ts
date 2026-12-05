import { flushSync } from "svelte";
import { expect, test } from "vitest";
import type { CraftMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { Work, watchActs } from "./work.svelte.ts";

/** The craft messages of the record `cat`. */
const crafts = recorded()
  .map((r) => r.message)
  .filter((m): m is CraftMessage => m.type === "craft");

test("a new craft keeps the selection and the isolation of what it still has, and opens the rows of its tree", () => {
  const work = new Work();
  work.selection.select(["rudder_port", "gone"], "tree");
  work.layers.isolate(["rudder_port", "gone"]);
  work.take(crafts[1]);
  expect(work.selection.things).toEqual(["rudder_port"]);
  expect(work.layers.isolated).toEqual(["rudder_port"]);
  expect(work.treeOpen.open.has("s/craft")).toBe(true);
});

test("a selection that the next craft still has is kept as it is", () => {
  const work = new Work();
  work.take(crafts[0]);
  work.selection.select(["front_foil"], "view");
  const things = work.selection.things;
  const acts = work.selection.acts;
  work.take(crafts[1]);
  expect(work.selection.things).toBe(things);
  expect(work.selection.from).toBe("view");
  expect(work.selection.acts).toBe(acts);
});

test("a selection of a thing that the craft loses is cleared, and that is not an act of the person", () => {
  const work = new Work();
  work.selection.select(["gone"], "view");
  const acts = work.selection.acts;
  work.take(crafts[1]);
  expect(work.selection.things).toEqual([]);
  expect(work.selection.empty).toBe(true);
  expect(work.selection.from).toBe(null);
  expect(work.selection.acts).toBe(acts);
  // no craft yet: nothing is kept
  work.selection.select(["front_foil"], "tree");
  work.take(null);
  expect(work.selection.things).toEqual([]);
});

test("watchActs calls its act at each select and each clear, not at the start and not for a new craft", () => {
  const work = new Work();
  const acts: string[][] = [];
  const stop = $effect.root(() => {
    watchActs(
      () => work.selection,
      (selection) => acts.push([...selection.things]),
    );
  });
  flushSync();
  expect(acts).toEqual([]);
  work.selection.select(["front_foil", "gone"], "view");
  flushSync();
  work.take(crafts[1]); // drops `gone`: not an act
  flushSync();
  work.selection.clear();
  flushSync();
  expect(acts).toEqual([["front_foil", "gone"], []]);
  stop();
});
