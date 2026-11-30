import { expect, test } from "vitest";
import { Selection } from "./selection.svelte.ts";

/** What the cursor in the text gives: things (text/places.ts, `targetAt`). */
const text = (things: string[]) => ({ things, inside: null });

test("a selection from the tree is the selection of the page", () => {
  const selection = new Selection();
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
  selection.select(["rudder_port"], "tree");
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.from).toBe("tree");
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
  selection.keep(["rudder_port", "front_foil"], [], [], []);
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.from).toBe("tree");
  selection.keep(["front_foil"], [], [], []);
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
  selection.fromText(text([]));
  expect(selection.things).toEqual(["front_foil"]);
  expect(selection.from).toBe("view");
  selection.fromText(text(["rudder_stbd", "rudder_port"]));
  expect(selection.things).toEqual(["rudder_stbd", "rudder_port"]);
  expect(selection.from).toBe("text");
  // now the selection came from the text: a place that makes nothing clears it
  selection.fromText(text([]));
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
  selection.fromText(text(["a"]));
  selection.fromText(text([]));
  selection.clear();
  selection.keep([], [], [], []);
  expect(selection.picks).toBe(3);
});

test("each act of the person counts; a new craft that drops a thing does not", () => {
  const selection = new Selection();
  selection.select(["rudder_port"], "view");
  selection.fromText(text([])); // a place in a comment: no change, but an act in the text
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.acts).toBe(2);
  selection.keep([], [], [], []); // a new craft with no rudder_port
  expect(selection.things).toEqual([]);
  expect(selection.from).toBe(null);
  expect(selection.acts).toBe(2);
  selection.clear();
  expect(selection.acts).toBe(3);
});

test("a group is a form of the selection: it has no thing, and a later thing clears it", () => {
  const selection = new Selection();
  selection.selectGroup("mass", "tree");
  expect(selection.things).toEqual([]);
  expect(selection.group).toBe("mass");
  expect(selection.gate).toBe(null);
  expect(selection.from).toBe("tree");
  expect(selection.empty).toBe(false);
  expect(selection.picks).toBe(1);
  expect(selection.acts).toBe(1);
  selection.select(["a"], "view");
  expect(selection.group).toBe(null);
  expect(selection.things).toEqual(["a"]);
  // a group clears the thing; the value row of a group has a place inside it
  selection.selectGroup("values", "tree", "beam_m");
  expect(selection.things).toEqual([]);
  expect(selection.inside).toBe("beam_m");
  expect(selection.picks).toBe(3);
  expect(selection.acts).toBe(3);
});

test("the cursor in a value of the text selects its group with the value inside; it is not a pick", () => {
  const selection = new Selection();
  selection.select(["front_foil"], "tree");
  selection.fromText({ group: "values", inside: "flap_eta" });
  expect(selection.things).toEqual([]);
  expect(selection.group).toBe("values");
  expect(selection.inside).toBe("flap_eta");
  expect(selection.from).toBe("text");
  expect(selection.picks).toBe(1); // the text marks, it does not go to the line
  expect(selection.acts).toBe(2);
  // the line `values:`: the group alone
  selection.fromText({ group: "values", inside: null });
  expect([selection.group, selection.inside]).toEqual(["values", null]);
  // then a place that makes nothing clears it: it came from the text
  selection.fromText(text([]));
  expect(selection.empty).toBe(true);
});

test("a target of a row selects its form: a gate, a group with its place, things with the place of the first", () => {
  const selection = new Selection();
  selection.selectTarget({ gate: "normals" }, "tree");
  expect([selection.gate, selection.group]).toEqual(["normals", null]);
  selection.selectTarget({ group: "values", inside: "beam_m" }, "tree");
  expect([selection.gate, selection.group, selection.inside]).toEqual([
    null,
    "values",
    "beam_m",
  ]);
  selection.selectTarget(
    { things: ["front_foil"], inside: "flaps.port_half" },
    "tree",
  );
  expect([selection.things, selection.group, selection.inside]).toEqual([
    ["front_foil"],
    null,
    "flaps.port_half",
  ]);
  expect(selection.picks).toBe(3);
});

test("a gate is a form of the selection: it clears the thing and the group", () => {
  const selection = new Selection();
  selection.selectGroup("values", "tree", "beam_m");
  selection.selectGate("normals", "tree");
  expect(selection.gate).toBe("normals");
  expect(selection.group).toBe(null);
  expect(selection.inside).toBe(null);
  expect(selection.things).toEqual([]);
  expect(selection.empty).toBe(false);
  expect(selection.picks).toBe(2);
  expect(selection.acts).toBe(2);
  selection.select(["front_foil"], "tree");
  expect(selection.gate).toBe(null);
  selection.selectGate("normals", "tree");
  expect(selection.things).toEqual([]);
  selection.clear();
  expect(selection.gate).toBe(null);
  expect(selection.empty).toBe(true);
  expect(selection.from).toBe(null);
});

test("a place inside a thing goes with the thing: a later selection of the thing alone clears it", () => {
  const selection = new Selection();
  expect(selection.empty).toBe(true);
  selection.select(["foil"], "tree", "flaps.f1");
  expect(selection.things).toEqual(["foil"]);
  expect(selection.inside).toBe("flaps.f1");
  const list = selection.things;
  selection.select(["foil"], "view");
  expect(selection.things).toBe(list); // the same list: the view draws nothing
  expect(selection.inside).toBe(null);
  selection.select(["foil"], "tree", "flaps.f1");
  selection.clear();
  expect(selection.inside).toBe(null);
});

/** The places of a tree (tree.ts, `keysOfTree`): a flap of a foil, a value of a group. */
const flap = { thing: "foil", group: null, inside: "flaps.f1" };
const beam = { thing: null, group: "values", inside: "beam_m" };

test("a new craft keeps a group or a gate that its tree still has; else the selection is empty", () => {
  const selection = new Selection();
  selection.selectGate("g", "tree");
  const acts = selection.acts;
  selection.keep(["a"], ["parts"], [], []);
  expect(selection.gate).toBe(null);
  expect(selection.empty).toBe(true);
  expect(selection.from).toBe(null);
  expect(selection.acts).toBe(acts); // not an act of the person
  selection.selectGroup("values", "tree", "beam_m");
  selection.keep([], ["values"], [], [beam]);
  expect(selection.group).toBe("values");
  expect(selection.inside).toBe("beam_m");
  expect(selection.from).toBe("tree");
  selection.keep([], ["parts"], [], []);
  expect(selection.group).toBe(null);
  expect(selection.inside).toBe(null);
  expect(selection.from).toBe(null);
  // the place inside a thing goes with its thing
  selection.select(["foil"], "tree", "flaps.f1");
  selection.keep(["foil"], [], [], [flap]);
  expect(selection.inside).toBe("flaps.f1");
  selection.keep(["other"], [], [], []);
  expect(selection.things).toEqual([]);
  expect(selection.inside).toBe(null);
  expect(selection.from).toBe(null);
});

test("a new craft that has no row of the place inside clears the place; the thing or the group stays", () => {
  const selection = new Selection();
  selection.select(["front_foil"], "tree", "flaps.port_half");
  const acts = selection.acts;
  // the foil is still there, its flap port_half is not
  selection.keep(
    ["front_foil"],
    ["parts"],
    [],
    [{ thing: "front_foil", group: null, inside: "flaps.stbd_half" }],
  );
  expect(selection.things).toEqual(["front_foil"]);
  expect(selection.inside).toBe(null);
  expect(selection.from).toBe("tree");
  expect(selection.acts).toBe(acts);
  // the value flap_eta is deleted; the group values stays
  selection.selectGroup("values", "tree", "flap_eta");
  selection.keep([], ["values"], [], [beam]);
  expect(selection.group).toBe("values");
  expect(selection.inside).toBe(null);
  expect(selection.from).toBe("tree");
  // a place of the same name in another group or on another thing is not the place
  selection.selectGroup("values", "tree", "flaps.f1");
  selection.keep([], ["values"], [], [flap]);
  expect(selection.inside).toBe(null);
  // a place that the tree has stays
  selection.select(["foil"], "view", "flaps.f1");
  selection.keep(["foil"], [], [], [beam, flap]);
  expect(selection.inside).toBe("flaps.f1");
});
