import { expect, test } from "vitest";
import type { SourceData } from "#lib/link/session.svelte.ts";
import { drawn } from "#lib/testing/drawn.ts";
import {
  CURVES,
  curveOf,
  curvePaths,
  elementWords,
  sectionPath,
  sectionPoints,
} from "./source.ts";

const FRONT = "assets/front_251017_v4.foil";
const { session } = drawn("minipoc");
const front = session.sources.get(FRONT)!;

test("the rows of a curve of one element are the rows first to first + count of its arrays", () => {
  const element = front.message.elements.find(
    (each) => each.name === "WingIBPort",
  )!;
  expect(element.part).toBe("front_foil");
  const chord = curveOf(front, element, "chord_m");
  const { first, count } = element;
  expect(chord.span).toEqual(
    (front.arrays.span_m as Float32Array).subarray(first, first + count),
  );
  expect(chord.values).toEqual(
    (front.arrays.chord_m as Float32Array).subarray(first, first + count),
  );
  expect(chord.values.length).toBe(33);
  // the four curves: chord, sweep, twist and section, each with its unit
  expect(CURVES.map((curve) => [curve.name, curve.label, curve.unit])).toEqual([
    ["chord_m", "chord", "m"],
    ["sweep_m", "sweep", "m"],
    ["twist_deg", "twist", "deg"],
    ["section", "section", "index"],
  ]);
  // one line for each element of a part, and the range of the values of all of them
  const drawing = curvePaths(front, "chord_m", { w: 200, h: 60 });
  expect(drawing.lines.map((line) => line.element)).toEqual(
    front.message.elements.filter((each) => each.part !== null),
  );
  const all = front.arrays.chord_m as Float32Array;
  expect(drawing.low).toBe(Math.min(...all));
  expect(drawing.high).toBe(Math.max(...all));
  expect(drawing.lines[0].d.startsWith("M")).toBe(true);
  expect(drawing.lines[0].d.split("L").length).toBe(33);
});

test("the points of a section: its upper points, then its lower points, two numbers each", () => {
  const section = front.message.sections[0];
  const points = sectionPoints(front, section);
  expect(points.length).toBe(2 * section.count);
  const all = front.arrays.section_points as Float32Array;
  expect(points).toEqual(
    all.subarray(2 * section.first, 2 * (section.first + section.count)),
  );
  // two lines in the box, x along the chord: the upper side and the lower side, each from
  // the leading edge (the airfoil holds each side so)
  const d = sectionPath(points, { w: 200, h: 40 });
  expect(d.startsWith("M")).toBe(true);
  expect(d.split("M").length - 1).toBe(2);
  expect(d.split("L").length + 1).toBe(section.count);
});

test("an element with no part has the words not used by a part", () => {
  expect(elementWords({ name: "Spare", part: null, first: 0, count: 0 })).toBe(
    "not used by a part",
  );
  expect(
    elementWords({
      name: "StrutPort",
      part: "front_strut_port",
      first: 0,
      count: 33,
    }),
  ).toBe("front_strut_port");
  // a source with no curve (a reference) has no line
  const hull: SourceData = session.sources.get("assets/MINIPOC_2m_cut.stl")!;
  expect(curvePaths(hull, "chord_m", { w: 200, h: 60 }).lines).toEqual([]);
});
