import { expect, test } from "vitest";
import { AxesMarker, axisArrows, MARKER_HEIGHT, MARKER_WIDTH } from "./axes.ts";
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
  // the list of the words, and the letter at the tip of each arrow
  const texts = [...marker.element.querySelectorAll("text[data-word]")].map(
    (t) => t.textContent,
  );
  expect(texts).toEqual(["x forward", "y starboard", "z down"]);
  const letters = [...marker.element.querySelectorAll("text[data-letter]")].map(
    (t) => t.textContent,
  );
  expect(letters).toEqual(["x", "y", "z"]);
  const name = marker.element.querySelector("svg")!.getAttribute("aria-label");
  expect(name).toBe(
    "Body axes: x forward points right; y starboard points to you; z down points down",
  );
});

test("the marker is at most 160 x 90 px, and the list of the words is right of the arrows", () => {
  expect(MARKER_WIDTH).toBeLessThanOrEqual(160);
  expect(MARKER_HEIGHT).toBeLessThanOrEqual(90);
  const marker = new AxesMarker();
  marker.update(START_VIEW);
  const lines = [...marker.element.querySelectorAll("text[data-word]")];
  const ys = lines.map((t) => Number(t.getAttribute("y")));
  expect(ys[1] - ys[0]).toBeGreaterThanOrEqual(16); // a line of 13 px text
  expect(ys[2] - ys[1]).toBeGreaterThanOrEqual(16);
  for (const line of lines)
    expect(Number(line.getAttribute("x"))).toBeGreaterThanOrEqual(78);
});

test("the letters do not cover each other and stay inside the part of the arrows, for any view", () => {
  const marker = new AxesMarker();
  const width = 78; // the part of the marker for the arrows
  const height = MARKER_HEIGHT;
  let seed = 7;
  const random = () =>
    ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
  let bad = 0;
  for (let k = 0; k < 500; k++) {
    const d: Vec3 = [random(), random(), random() * 0.98];
    marker.update({ ...START_VIEW, position: d, target: [0, 0, 0] });
    const boxes = [...marker.element.querySelectorAll("text[data-letter]")].map(
      (t) => ({
        x: Number(t.getAttribute("x")) - 4.5, // the letter is centred on its x
        y: Number(t.getAttribute("y")) - 7,
        w: 9,
        h: 14,
      }),
    );
    expect(boxes).toHaveLength(3);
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
