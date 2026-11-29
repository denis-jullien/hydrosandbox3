import { expect, test } from "vitest";
import { Selection } from "./selection.svelte.ts";

test("a selection from the tree is the selection of the page", () => {
  const selection = new Selection();
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
  selection.select(["rudder_port"], "tree");
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.from).toBe("tree");
  expect(selection.has("rudder_port")).toBe(true);
  expect(selection.has("rudder_stbd")).toBe(false);
  // a later selection replaces it, whatever its source
  selection.select(["references.planform"], "view");
  expect(selection.things).toEqual(["references.planform"]);
  expect(selection.from).toBe("view");
  selection.clear();
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
});

test("the selection keeps each thing that the new craft still has, by name", () => {
  const selection = new Selection();
  selection.select(["rudder_port", "rudder_stbd"], "tree");
  selection.keep(["rudder_port", "front_foil"]);
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.from).toBe("tree");
  selection.keep(["front_foil"]);
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
});

test("a selection of no thing is a clear; a thing is not twice in it", () => {
  const selection = new Selection();
  selection.select(["a", "a", "b"], "tree");
  expect(selection.things).toEqual(["a", "b"]);
  selection.select([], "tree");
  expect(selection.from).toBe(null);
});
