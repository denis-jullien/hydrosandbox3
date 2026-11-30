import { expect, test } from "vitest";
import {
  AXIS_COLOURS,
  axisArrows,
  BodyTriad,
  TRIAD_SIZE_PX,
  triadLayout,
} from "./axes.ts";
import { preset, START_VIEW, type Vec3 } from "./camera.ts";

type Point = { x: number; y: number };

const arrows = (name: Parameters<typeof preset>[0]) => {
  const list = axisArrows(preset(name, START_VIEW));
  return Object.fromEntries(list.map((a) => [a.axis, a]));
};
const AXES = ["x", "y", "z"] as const;

test("the words of the arrows", () => {
  expect(axisArrows(START_VIEW).map((a) => a.label)).toEqual([
    "x forward",
    "y starboard",
    "z down",
  ]);
});

test("in the side view z down points down the screen and x forward to the right", () => {
  const { x, y, z } = arrows("side");
  expect(z.dy).toBeGreaterThan(0.99); // the screen y is down
  expect(x.dx).toBeGreaterThan(0.99);
  // the camera is at starboard: +y body points to the person
  expect(Math.hypot(y.dx, y.dy)).toBeLessThan(0.01);
  expect(y.depth).toBeLessThan(-0.99);
});

test("in the top view x forward points up the screen and y starboard to the right", () => {
  const { x, y, z } = arrows("top");
  expect(x.dy).toBeLessThan(-0.99);
  expect(y.dx).toBeGreaterThan(0.99);
  expect(z.depth).toBeGreaterThan(0.99); // into the screen, away from the person
});

test("in the front view y starboard points to the left of the screen", () => {
  const { x, y, z } = arrows("front");
  expect(y.dx).toBeLessThan(-0.99);
  expect(z.dy).toBeGreaterThan(0.99);
  expect(x.depth).toBeLessThan(-0.99); // the bow points to the person
});

test("the triad box is 80 px", () => {
  expect(TRIAD_SIZE_PX).toBe(80);
});

test("an axis in the screen plane is an arrow of 24 to 28 px with a head; an axis across the screen has a circle of 12 px with a dot (to the person) or a cross (away)", () => {
  const length = (l: { start: Point; end: Point }) =>
    Math.hypot(l.end.x - l.start.x, l.end.y - l.start.y);
  const top = preset("top", START_VIEW);
  const lines = triadLayout(top).lines;
  for (const axis of ["x", "y"] as const) {
    expect(length(lines[axis])).toBeGreaterThanOrEqual(24);
    expect(length(lines[axis])).toBeLessThanOrEqual(28);
  }
  const triad = new BodyTriad();
  triad.update(top);
  const svg = triad.element.querySelector("svg")!;
  // each arrow: a line and a head of 6 px or more, 6 px wide or more
  for (const axis of ["x", "y"]) {
    expect(svg.querySelector(`line[data-axis="${axis}"]`)).not.toBeNull();
    const head = svg.querySelector(`polygon[data-axis="${axis}"]`)!;
    const [tip, a, b] = head
      .getAttribute("points")!
      .split(" ")
      .map((p) => p.split(",").map(Number));
    const base = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    expect(
      Math.hypot(tip[0] - base[0], tip[1] - base[1]),
    ).toBeGreaterThanOrEqual(6);
    expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeGreaterThanOrEqual(6);
  }
  // the sign of z (away): a circle with a cross
  const outer = (c: Element) =>
    Number(c.getAttribute("r")) + Number(c.getAttribute("stroke-width")) / 2;
  const away = svg.querySelector('circle[data-sign="z"]')!;
  expect(outer(away)).toBeCloseTo(6, 6);
  expect(svg.querySelector('path[data-sign="z"][data-away]')).not.toBeNull();
  // the sign of y in the Side view (to the person): a circle with a dot, and no cross
  triad.update(preset("side", START_VIEW));
  const signs = [...svg.querySelectorAll('circle[data-sign="y"]')];
  expect(signs).toHaveLength(2);
  expect(outer(signs[0])).toBeCloseTo(6, 6);
  expect(Number(signs[1].getAttribute("r"))).toBeGreaterThanOrEqual(2);
  expect(svg.querySelector("[data-away]")).toBeNull();
});

test("in the 3/4 view the line z of the triad goes down the screen, x to the right and y to the left", () => {
  const { lines } = triadLayout(preset("three_quarter", START_VIEW));
  expect(lines.z.end.y - lines.z.start.y).toBeGreaterThan(5);
  expect(lines.x.end.x - lines.x.start.x).toBeGreaterThan(5); // to the side of the face Bow
  expect(lines.y.end.x - lines.y.start.x).toBeLessThan(-5); // to the side of the face Stbd
  // the three lines start at one point
  for (const axis of AXES) expect(lines[axis].start).toEqual(lines.x.start);
});

test("in the Top view the line x goes up the screen and the line z is shorter than 2 px; the triad shows the sign of z (away from the person)", () => {
  const view = preset("top", START_VIEW);
  const { lines } = triadLayout(view);
  expect(lines.x.end.y - lines.x.start.y).toBeLessThan(-5);
  const z = Math.hypot(
    lines.z.end.x - lines.z.start.x,
    lines.z.end.y - lines.z.start.y,
  );
  expect(z).toBeLessThan(2);
  const triad = new BodyTriad();
  triad.update(view);
  // the sign of an axis away from the person: a cross in a circle, in the colour of z
  const sign = triad.element.querySelectorAll('[data-sign="z"]');
  expect(sign.length).toBeGreaterThan(0);
  expect(triad.element.querySelector('[data-sign="z"][data-away]')).not.toBe(
    null,
  );
  expect(triad.element.querySelector('line[data-axis="z"]')).toBeNull();
});

test("the triad has the three letters x, y, z and no words; each letter is 13 px or more in the colour of its axis, on a casing of the view ground", () => {
  const triad = new BodyTriad();
  triad.update(preset("three_quarter", START_VIEW));
  const svg = triad.element.querySelector("svg")!;
  expect(svg.style.color).toBe("var(--view-background)");
  const letters = [...triad.element.querySelectorAll("text")];
  expect(letters.map((t) => t.textContent)).toEqual(["x", "y", "z"]);
  for (const t of letters) {
    const axis = t.textContent as "x" | "y" | "z";
    expect(Number(t.getAttribute("font-size"))).toBeGreaterThanOrEqual(13);
    expect(t.getAttribute("fill")).toBe(AXIS_COLOURS[axis]);
    // the casing: a stroke of the view ground under the fill
    expect(t.getAttribute("stroke")).toBe("currentColor");
    expect(t.getAttribute("paint-order")).toBe("stroke");
  }
  expect(triad.element.textContent).toBe("xyz");
  // each line has a casing under it; the casings come before each line (the origin is shared)
  const shapes = [...svg.children];
  const lastCasing = Math.max(
    ...shapes.map((e, k) => (e.hasAttribute("data-casing") ? k : -1)),
  );
  const firstLine = shapes.findIndex(
    (e) => e.tagName === "line" && !e.hasAttribute("data-casing"),
  );
  expect(lastCasing).toBeGreaterThanOrEqual(0);
  expect(firstLine).toBeGreaterThan(lastCasing);
  for (const casing of svg.querySelectorAll("[data-casing]"))
    expect(casing.getAttribute("stroke")).toBe("currentColor");
});

test("the triad has no card: no border, no ground; it takes the pointer; it says where each axis points", () => {
  const triad = new BodyTriad();
  triad.update(preset("side", START_VIEW));
  const style = triad.element.style;
  expect(style.border).toBe("");
  expect(style.background).toBe("");
  expect(style.boxShadow).toBe("");
  expect(style.width).toBe("80px");
  expect(style.height).toBe("80px");
  expect(style.pointerEvents).toBe("auto");
  expect(triad.element.hasAttribute("data-body-axes")).toBe(true);
  const name = triad.element.querySelector("svg")!.getAttribute("aria-label");
  expect(name).toBe(
    "Body axes: x forward points right; y starboard points to you; z down points down",
  );
});

test("for any view the letters, the line ends and each drawn shape with its casing are inside the box of the triad, and no two letters cover each other", () => {
  const triad = new BodyTriad();
  const size = TRIAD_SIZE_PX;
  let seed = 7;
  const random = () =>
    ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
  let bad = 0;
  const views = [
    preset("three_quarter", START_VIEW),
    preset("top", START_VIEW),
    preset("side", START_VIEW),
  ];
  for (let k = 0; k < 500; k++) {
    const d: Vec3 = [random(), random(), random() * 0.98];
    views.push({ ...START_VIEW, position: d, target: [0, 0, 0] });
  }
  for (const view of views) {
    triad.update(view);
    const { lines } = triadLayout(view);
    for (const axis of AXES)
      for (const p of [lines[axis].start, lines[axis].end]) {
        expect(p.x).toBeGreaterThanOrEqual(0);
        expect(p.x).toBeLessThanOrEqual(size);
        expect(p.y).toBeGreaterThanOrEqual(0);
        expect(p.y).toBeLessThanOrEqual(size);
      }
    // nothing is cut by the box: each line, head and sign, with half of its stroke
    for (const shape of triad.element.querySelectorAll(
      "line, polygon, circle",
    )) {
      const number = (name: string) => Number(shape.getAttribute(name) ?? 0);
      const half = number("stroke-width") / 2;
      const points =
        shape.tagName === "line"
          ? [
              [number("x1"), number("y1")],
              [number("x2"), number("y2")],
            ]
          : shape.tagName === "polygon"
            ? shape
                .getAttribute("points")!
                .split(" ")
                .map((p) => p.split(",").map(Number))
            : [[number("cx"), number("cy")]];
      const reach = half + (shape.tagName === "circle" ? number("r") : 0);
      for (const [x, y] of points) {
        expect(x - reach).toBeGreaterThanOrEqual(0);
        expect(x + reach).toBeLessThanOrEqual(size);
        expect(y - reach).toBeGreaterThanOrEqual(0);
        expect(y + reach).toBeLessThanOrEqual(size);
      }
    }
    const boxes = [...triad.element.querySelectorAll("text")].map((t) => ({
      x: Number(t.getAttribute("x")) - 5, // the letter is centred on its x
      y: Number(t.getAttribute("y")) - 7.5,
      w: 10, // the box of a letter of 14 px
      h: 15,
    }));
    expect(boxes).toHaveLength(3);
    for (const b of boxes) {
      expect(b.x).toBeGreaterThanOrEqual(0);
      expect(b.x + b.w).toBeLessThanOrEqual(size);
      expect(b.y).toBeGreaterThanOrEqual(0);
      expect(b.y + b.h).toBeLessThanOrEqual(size);
    }
    for (let i = 0; i < 3; i++)
      for (let j = i + 1; j < 3; j++) {
        const [a, b] = [boxes[i], boxes[j]];
        if (
          a.x < b.x + b.w &&
          b.x < a.x + a.w &&
          a.y < b.y + b.h &&
          b.y < a.y + a.h
        )
          bad += 1;
      }
  }
  expect(bad).toBe(0);
});
