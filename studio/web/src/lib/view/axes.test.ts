import { expect, test } from "vitest";
import { AxesMarker, axisArrows } from "./axes.ts";
import { preset, START_VIEW, type Vec3 } from "./camera.ts";

const arrows = (name: Parameters<typeof preset>[0]) => {
  const list = axisArrows(preset(name, START_VIEW));
  return Object.fromEntries(list.map((a) => [a.axis, a]));
};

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

test("the marker draws the three words and says where each axis points", () => {
  const marker = new AxesMarker();
  marker.update(preset("side", START_VIEW));
  const texts = [...marker.element.querySelectorAll("text")].map(
    (t) => t.textContent,
  );
  expect(texts).toEqual(["x forward", "y starboard", "z down"]);
  const name = marker.element.querySelector("svg")!.getAttribute("aria-label");
  expect(name).toBe(
    "Body axes: x forward points right; y starboard points to you; z down points down",
  );
});

test("the words do not cover each other and stay inside the marker, for any view", () => {
  const marker = new AxesMarker();
  const svg = marker.element.querySelector("svg")!;
  const width = Number(svg.getAttribute("width"));
  const height = Number(svg.getAttribute("height"));
  let seed = 7;
  const random = () =>
    ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
  let bad = 0;
  for (let k = 0; k < 500; k++) {
    const d: Vec3 = [random(), random(), random() * 0.98];
    marker.update({ ...START_VIEW, position: d, target: [0, 0, 0] });
    const boxes = [...marker.element.querySelectorAll("text")].map((t) => ({
      x: Number(t.getAttribute("x")),
      y: Number(t.getAttribute("y")) - 8,
      w: t.textContent!.length * 7.5,
      h: 16,
    }));
    for (const b of boxes) {
      expect(b.x).toBeGreaterThanOrEqual(0);
      expect(b.x + b.w).toBeLessThanOrEqual(width);
      expect(b.y).toBeGreaterThanOrEqual(0);
      expect(b.y + b.h).toBeLessThanOrEqual(height);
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
