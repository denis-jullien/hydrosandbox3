import { flushSync } from "svelte";
import { expect, test } from "vitest";
import { recordedOf } from "#lib/testing/record.ts";
import { Work, watchActs } from "./work.svelte.ts";

const craft = recordedOf("small", "craft");
const tree = recordedOf("small", "tree").nodes;

test("a new picture keeps the selection and the isolation of what it still has, and opens the rows of its tree", () => {
  const work = new Work();
  work.selection.select(["wing", "gone"], "tree");
  work.layers.isolate(["wing", "gone"]);
  work.take(craft, tree);
  expect(work.selection.things).toEqual(["wing"]);
  expect(work.layers.isolated).toEqual(["wing"]);
  expect(work.treeOpen.open.has("s/craft")).toBe(true);
  expect(work.treeOpen.open.has("foils")).toBe(true);
});

test("a selection that the next picture still has is kept as it is", () => {
  const work = new Work();
  work.take(craft, tree);
  work.selection.select(["wing"], "view");
  const things = work.selection.things;
  const acts = work.selection.acts;
  work.take(craft, tree);
  expect(work.selection.things).toBe(things);
  expect(work.selection.from).toBe("view");
  expect(work.selection.acts).toBe(acts);
});

test("a selection of a thing that the picture loses is cleared, and that is not an act of the person", () => {
  const work = new Work();
  work.selection.select(["gone"], "view");
  const acts = work.selection.acts;
  work.take(craft, tree);
  expect(work.selection.things).toEqual([]);
  expect(work.selection.empty).toBe(true);
  expect(work.selection.from).toBe(null);
  expect(work.selection.acts).toBe(acts);
});

test("watchActs calls its act at each select and each clear, not at the start and not for a new picture", () => {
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
  work.selection.select(["wing", "gone"], "view");
  flushSync();
  work.take(craft, tree); // drops `gone`: not an act
  flushSync();
  work.selection.clear();
  flushSync();
  expect(acts).toEqual([["wing", "gone"], []]);
  stop();
});
