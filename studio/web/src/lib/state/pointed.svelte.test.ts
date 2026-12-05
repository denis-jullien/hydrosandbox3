import { expect, test } from "vitest";
import { beside, Pointed } from "./pointed.svelte.ts";
import { Selection } from "./selection.svelte.ts";

const part = {
  kind: "part" as const,
  name: "rudder_port",
  point: [1, 2, 3] as const,
};
const hull = {
  kind: "reference" as const,
  name: "lifting_surfaces",
  group: "StrutPort",
  point: [0.94812, -0.37249, 0.288] as const,
};

test("a click on a part selects it from the view; a click on empty space clears", () => {
  const pointed = new Pointed();
  const selection = new Selection();
  pointed.click(part, selection);
  expect(selection.things).toEqual(["rudder_port"]);
  expect(selection.from).toBe("view");
  expect(pointed.box).toBeNull();
  pointed.click(null, selection);
  expect(selection.things).toEqual([]);
});

test("a click on a reference keeps the selection and opens the box; the next click closes it", () => {
  const pointed = new Pointed();
  const selection = new Selection();
  selection.select(["front_foil"], "tree");
  pointed.click(hull, selection);
  expect(selection.things).toEqual(["front_foil"]);
  expect(selection.from).toBe("tree");
  expect(pointed.box).toEqual({
    text: "lifting_surfaces: StrutPort at (0.948, -0.372, 0.288) m body axes",
    title: "(0.94812, -0.37249, 0.288) m body axes",
    point: [0.94812, -0.37249, 0.288],
    reference: "lifting_surfaces",
    group: "StrutPort",
  });
  pointed.click(part, selection);
  expect(pointed.box).toBeNull();
  pointed.click(hull, selection);
  pointed.closeBox();
  expect(pointed.box).toBeNull();
});

test("a hover names the thing under the cursor; nothing under it: no name", () => {
  const pointed = new Pointed();
  pointed.hovered(hull, 10, 20);
  expect(pointed.hover).toEqual({
    text: "lifting_surfaces: StrutPort",
    x: 10,
    y: 20,
    kind: "reference",
    name: "lifting_surfaces",
  });
  const same = pointed.hover;
  pointed.hovered(hull, 10, 20);
  expect(pointed.hover).toBe(same); // no new value: nothing to update
  pointed.hovered(part, 11, 20);
  expect(pointed.hover?.text).toBe("rudder_port");
  pointed.hovered(null, 0, 0);
  expect(pointed.hover).toBeNull();
});

test("a text goes right of and under its place, or left and over it at the edge of the window", () => {
  const window = { w: 1000, h: 800 };
  const size = { w: 300, h: 40 };
  expect(beside({ x: 100, y: 100 }, size, window, 14)).toEqual({
    x: 114,
    y: 114,
  });
  expect(beside({ x: 900, y: 790 }, size, window, 14)).toEqual({
    x: 586,
    y: 736,
  });
  // a text wider than the window starts at its left edge
  expect(beside({ x: 500, y: 100 }, { w: 1200, h: 40 }, window, 14).x).toBe(0);
});

test("the box and the hover go when their reference or part is removed or made again", () => {
  const pointed = new Pointed();
  const selection = new Selection();
  const none = { parts: new Set<string>(), references: new Set<string>() };
  pointed.click(hull, selection);
  pointed.hovered(part, 5, 5);
  pointed.forget(none);
  expect(pointed.box).not.toBeNull();
  expect(pointed.hover).not.toBeNull();
  pointed.forget({ parts: new Set(["rudder_port"]), references: new Set() });
  expect(pointed.hover).toBeNull(); // the hovered part was made again
  expect(pointed.box).not.toBeNull();
  pointed.hovered(hull, 5, 5);
  pointed.forget({
    parts: new Set(),
    references: new Set(["lifting_surfaces"]),
  });
  expect(pointed.box).toBeNull();
  expect(pointed.hover).toBeNull();
});

test("clear removes the box and the hover (the drawing is disposed)", () => {
  const pointed = new Pointed();
  pointed.click(hull, new Selection());
  pointed.hovered(part, 1, 1);
  pointed.clear();
  expect(pointed.box).toBeNull();
  expect(pointed.hover).toBeNull();
});

test("the box goes when its group is no longer shown", () => {
  const pointed = new Pointed();
  pointed.click(hull, new Selection());
  pointed.keepShown({ group: () => true });
  expect(pointed.box).not.toBeNull();
  pointed.keepShown({
    group: (reference, group) =>
      !(reference === "lifting_surfaces" && group === "StrutPort"),
  });
  expect(pointed.box).toBeNull();
});
