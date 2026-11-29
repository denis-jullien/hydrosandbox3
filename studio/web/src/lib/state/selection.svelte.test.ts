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

test("the cursor in the text selects its things; where it makes nothing it clears only a selection that came from the text", () => {
  const selection = new Selection();
  selection.select(["front_foil"], "view");
  // a click in a comment does not throw away a selection made in the view
  selection.fromText([]);
  expect(selection.things).toEqual(["front_foil"]);
  expect(selection.from).toBe("view");
  selection.fromText(["rudder_stbd", "rudder_port"]);
  expect(selection.things).toEqual(["rudder_stbd", "rudder_port"]);
  expect(selection.from).toBe("text");
  // now the selection came from the text: a place that makes nothing clears it
  selection.fromText([]);
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
});

test("a selection of the same things keeps its list: the view does not draw again", () => {
  const selection = new Selection();
  selection.select(["a", "b"], "tree");
  const before = selection.things;
  selection.select(["a", "b"], "text");
  expect(selection.things).toBe(before);
  expect(selection.from).toBe("text");
  selection.select(["b", "a"], "text");
  expect(selection.things).not.toBe(before);
});

test("each selection from the tree or the view counts, also of the same things; the text and a clear do not", () => {
  const selection = new Selection();
  expect(selection.picks).toBe(0);
  selection.select(["a"], "tree");
  const list = selection.things;
  selection.select(["a"], "tree"); // a second click on the same node
  expect(selection.picks).toBe(2);
  expect(selection.things).toBe(list); // the same list: the view draws nothing
  selection.select(["a"], "view");
  expect(selection.picks).toBe(3);
  selection.fromText(["a"]);
  selection.fromText([]);
  selection.clear();
  selection.keep([]);
  expect(selection.picks).toBe(3);
});

test("each act of the person counts; a new craft that drops a thing does not", () => {
  const selection = new Selection();
  selection.select(["rudder_port"], "view");
  selection.fromText([]); // a place in a comment: no change, but an act in the text
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.acts).toBe(2);
  selection.keep([]); // a new craft with no rudder_port
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
  expect(selection.acts).toBe(2);
  selection.clear();
  expect(selection.acts).toBe(3);
});
