import { expect, test } from "vitest";
import { Color } from "three/webgpu";
import {
  axisLines,
  GRID_COLOURS,
  GridAxes,
  gridFade,
  gridLines,
  gridPieces,
  gridStep,
  gridText,
  type Segment,
} from "./grid.ts";

/** True when `v` is a whole multiple of `step` within 1e-9. */
const whole = (v: number, step: number) =>
  Math.abs(v / step - Math.round(v / step)) * step < 1e-9;

/** The value that is the same at all the points of a line (its offset from the origin), or
 *  null when the line is not parallel to x or to y. */
function offsetOf([a, b]: Segment): { axis: "x" | "y"; at: number } | null {
  if (a[0] === b[0]) return { axis: "x", at: a[0] };
  if (a[1] === b[1]) return { axis: "y", at: a[1] };
  return null;
}

test("gridStep: the value of 1, 2, 5 times a power of ten nearest (in log) to a twentieth of the size", () => {
  expect(gridStep(2.0)).toBe(0.1);
  expect(gridStep(1.0)).toBe(0.05);
  expect(gridStep(3.0)).toBe(0.2);
  expect(gridStep(0.001)).toBe(0.00005);
  expect(gridStep(100)).toBe(5);
  for (const bad of [NaN, 0, -1, Infinity]) expect(gridStep(bad)).toBe(0.1);
});

test("gridLines(0.1, 2.0): each line is on z = 0 at a whole count of steps from the origin; the lines through the origin and each tenth line are major", () => {
  const { minor, major } = gridLines(0.1, 2.0);
  const all = [...minor, ...major];
  for (const segment of all)
    for (const point of segment) {
      expect(point[2]).toBe(0);
      expect(whole(point[0], 0.1)).toBe(true);
      expect(whole(point[1], 0.1)).toBe(true);
    }
  const offsets = all.map(offsetOf);
  expect(offsets).not.toContain(null);
  // one line has all its points at x = 0 and one at y = 0; both are major
  const atZero = (axis: "x" | "y") => (s: Segment) =>
    offsetOf(s)?.axis === axis && offsetOf(s)?.at === 0;
  expect(all.filter(atZero("x"))).toHaveLength(1);
  expect(all.filter(atZero("y"))).toHaveLength(1);
  expect(major.filter(atZero("x"))).toHaveLength(1);
  expect(major.filter(atZero("y"))).toHaveLength(1);
  for (const segment of major)
    expect(whole(offsetOf(segment)!.at, 1.0)).toBe(true);
  for (const segment of minor)
    expect(whole(offsetOf(segment)!.at, 1.0)).toBe(false);
  // n = 120 (120 * 0.1 = 6 * 2.0): from -n to n steps, in x and in y
  expect(all).toHaveLength(2 * (2 * 120 + 1));
  expect(major).toHaveLength(2 * (2 * 12 + 1));
  // each line goes from -n to n steps
  for (const [a, b] of all) {
    const along = a[0] === b[0] ? 1 : 0;
    expect(Math.min(a[along], b[along])).toBeCloseTo(-12, 9);
    expect(Math.max(a[along], b[along])).toBeCloseTo(12, 9);
  }
});

test("gridLines has a finite count of lines for a craft of 1 mm, of 100 m, and at most 400 steps each side", () => {
  const small = gridLines(gridStep(0.001), 0.001);
  const large = gridLines(gridStep(100), 100);
  for (const { minor, major } of [small, large]) {
    const count = minor.length + major.length;
    expect(Number.isFinite(count)).toBe(true);
    expect(count).toBe(2 * (2 * 120 + 1));
  }
  const capped = gridLines(0.001, 1000);
  expect(capped.minor.length + capped.major.length).toBe(2 * (2 * 400 + 1));
  for (const { minor, major } of [
    gridLines(0.1, NaN),
    gridLines(0.1, Infinity),
  ])
    expect(minor.length + major.length).toBeLessThanOrEqual(2 * (2 * 400 + 1));
});

test("axisLines(2.0): three segments from the origin, 1.2 m along +x, +y and +z of the body axes", () => {
  expect(axisLines(2.0)).toEqual([
    [
      [0, 0, 0],
      [1.2, 0, 0],
    ],
    [
      [0, 0, 0],
      [0, 1.2, 0],
    ],
    [
      [0, 0, 0],
      [0, 0, 1.2],
    ],
  ]);
});

test("gridText: the digits of the step with no exponent; mm under 0.01 m", () => {
  expect(gridText(0.1)).toBe("grid 0.1 m");
  expect(gridText(0.005)).toBe("grid 5 mm");
  expect(gridText(5)).toBe("grid 5 m");
  expect(gridText(0.00005)).toBe("grid 0.05 mm");
  expect(gridText(0.05)).toBe("grid 0.05 m");
  expect(gridText(0.01)).toBe("grid 0.01 m");
  expect(gridText(5e-11)).toBe("grid 0.00000005 mm");
  expect(gridText(50)).toBe("grid 50 m");
});

test("gridFade: 1 to 3 sizes from the origin, 0 from 6 sizes, a straight line between", () => {
  expect(gridFade(0, 2)).toBe(1);
  expect(gridFade(6, 2)).toBe(1);
  expect(gridFade(9, 2)).toBeCloseTo(0.5, 12);
  expect(gridFade(12, 2)).toBe(0);
  expect(gridFade(20, 2)).toBe(0);
});

test("gridPieces: each piece lies on a grid line, the fade at each end is gridFade of the larger of |x| and |y| there, no piece is out of 6 sizes, and the count is 3 for each line in reach", () => {
  const step = 0.1;
  const size = 2.0;
  const lines = gridLines(step, size);
  const pieces = gridPieces(step, size);
  for (const kind of ["minor", "major"] as const) {
    const offsets = new Set(
      lines[kind].map((s) => `${offsetOf(s)!.axis}${offsetOf(s)!.at}`),
    );
    for (const { segment, fade } of pieces[kind]) {
      const o = offsetOf(segment)!;
      expect(offsets.has(`${o.axis}${o.at}`)).toBe(true);
      segment.forEach((point, k) => {
        expect(point[2]).toBe(0);
        const d = Math.max(Math.abs(point[0]), Math.abs(point[1]));
        expect(d).toBeLessThanOrEqual(6 * size + 1e-12);
        expect(fade[k]).toBeCloseTo(gridFade(d, size), 12);
      });
    }
  }
  // the fade is a straight line along each piece (the GPU mixes the colours of the two ends
  // in a straight line): at a quarter, at the middle and at three quarters of each piece
  const d = (p: readonly number[]) => Math.max(Math.abs(p[0]), Math.abs(p[1]));
  for (const { segment, fade } of [...pieces.minor, ...pieces.major]) {
    const [a, b] = segment;
    for (const t of [0.25, 0.5, 0.75]) {
      const p = [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];
      expect(gridFade(d(p), size)).toBeCloseTo(
        fade[0] + t * (fade[1] - fade[0]),
        12,
      );
    }
  }
  // the lines at 6 sizes or more have no piece; each other line has three
  const reach = 2 * (2 * 119 + 1);
  expect(pieces.minor.length + pieces.major.length).toBe(3 * reach);
});

test("GridAxes: made again only for a new size; a craft with no size has the step 0.1 m and lines for 2 m", () => {
  const grid = new GridAxes();
  expect(grid.sync(NaN)).toBe(true);
  expect(grid.step_m).toBe(0.1);
  expect(grid.lines).toBe(2 * (2 * 120 + 1)); // 6 * 2 m / 0.1 m = 120 steps
  expect(grid.sync(NaN)).toBe(false);
  expect(grid.sync(1.06)).toBe(true);
  expect(grid.step_m).toBe(0.05);
  expect(grid.sync(1.06)).toBe(false);
  expect(grid.segments).toBeLessThan(4000);
  expect(grid.group.children.length).toBe(5); // minor, major and the three axes
  grid.dispose();
});

test("the colours of the grid with no page are the line colours mixed toward the view ground", () => {
  const grid = new GridAxes();
  grid.sync(2.0);
  const minor = grid.group.getObjectByName("grid")!;
  const geometry = (
    minor as unknown as {
      geometry: { getAttribute(n: string): { array: Float32Array } };
    }
  ).geometry;
  const colours = geometry.getAttribute("instanceColorStart").array;
  const line = new Color(GRID_COLOURS.minor);
  const ground = new Color(GRID_COLOURS.ground);
  // the first piece of the first minor line: the line at -119 steps (5.95 m, fade 1/60), its
  // inner piece has the same colour at both ends
  const first = new Color(colours[0], colours[1], colours[2]);
  const expected = ground.clone().lerp(line, gridFade(11.9, 2.0));
  expect(first.r).toBeCloseTo(expected.r, 6);
  expect(first.g).toBeCloseTo(expected.g, 6);
  expect(first.b).toBeCloseTo(expected.b, 6);
  grid.dispose();
});
