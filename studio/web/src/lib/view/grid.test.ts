import { expect, test } from "vitest";
import { drawn } from "#lib/testing/drawn.ts";
import { craftSize } from "./mass_marks.ts";
import {
  axisLines,
  GRID_COLOURS,
  GridAxes,
  gridFade,
  gridLines,
  gridDrawn,
  gridFadeAt,
  gridSightFade,
  gridSize,
  gridStep,
  gridText,
  SIGHT_FULL_RAD,
  SIGHT_NONE_RAD,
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

test("axisLines(2.0): three segments from the origin, 0.5 m (a quarter of the size) along +x, +y and +z of the body axes", () => {
  expect(axisLines(2.0)).toEqual([
    [
      [0, 0, 0],
      [0.5, 0, 0],
    ],
    [
      [0, 0, 0],
      [0, 0.5, 0],
    ],
    [
      [0, 0, 0],
      [0, 0, 0.5],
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

test("gridSightFade: 0 when the line of sight is 10 degrees or less from the plane, 1 from 30 degrees, a straight line in the sine between; the two sides of the plane are the same", () => {
  const deg = (d: number) => (d * Math.PI) / 180;
  expect(SIGHT_NONE_RAD).toBeCloseTo(deg(10), 12);
  expect(SIGHT_FULL_RAD).toBeCloseTo(deg(30), 12);
  expect(gridSightFade(0)).toBe(0); // along the plane: the Side, Front and Back views
  expect(gridSightFade(deg(5))).toBe(0);
  expect(gridSightFade(deg(10))).toBeCloseTo(0, 12);
  expect(gridSightFade(deg(30))).toBeCloseTo(1, 12);
  expect(gridSightFade(deg(35.26))).toBe(1); // the 3/4 view at the target
  expect(gridSightFade(deg(90))).toBe(1); // the Top view
  // between: (sin 20 - sin 10) / (sin 30 - sin 10)
  const half =
    (Math.sin(deg(20)) - Math.sin(deg(10))) / (0.5 - Math.sin(deg(10)));
  expect(gridSightFade(deg(20))).toBeCloseTo(half, 12);
  expect(half).toBeGreaterThan(0.5);
  expect(half).toBeLessThan(0.52);
  // it rises with the angle
  for (let d = 0; d < 90; d += 1)
    expect(gridSightFade(deg(d + 1))).toBeGreaterThanOrEqual(
      gridSightFade(deg(d)),
    );
  // from under the plane: the same
  for (const d of [3, 12, 20, 29, 60])
    expect(gridSightFade(deg(-d))).toBe(gridSightFade(deg(d)));
});

test("gridFadeAt: the fade of a place is by its distance from the origin in the plane (round, not square)", () => {
  const size = 2.0;
  const diagonal = (sizes: number) => (sizes * size) / Math.SQRT2;
  // on a diagonal at 3.5 sizes: 5/6 (the larger of |x| and |y| is 2.47 sizes: it would give 1)
  expect(gridFadeAt(diagonal(3.5), diagonal(3.5), size)).toBeCloseTo(5 / 6, 12);
  expect(gridFadeAt(diagonal(6), -diagonal(6), size)).toBe(0);
  expect(gridFadeAt(3 * size, 0, size)).toBe(1);
  expect(gridFadeAt(0, -4.5 * size, size)).toBeCloseTo(0.5, 12);
  // one rule: gridFade of the distance
  for (const [x, y] of [
    [1.3, -7.1],
    [-9.2, 4.4],
    [0.2, 0.1],
  ])
    expect(gridFadeAt(x, y, size)).toBe(gridFade(Math.hypot(x, y), size));
});

test("gridDrawn: the lines of gridLines cut at the circle of 6 sizes; a line at 6 sizes or more is not drawn", () => {
  const step = 0.1;
  const size = 2.0;
  const lines = gridLines(step, size);
  const drawn = gridDrawn(step, size);
  for (const kind of ["minor", "major"] as const) {
    const offsets = new Set(
      lines[kind].map((s) => `${offsetOf(s)!.axis}${offsetOf(s)!.at}`),
    );
    for (const segment of drawn[kind]) {
      const o = offsetOf(segment)!;
      expect(offsets.has(`${o.axis}${o.at}`)).toBe(true);
      for (const point of segment) {
        expect(point[2]).toBe(0);
        // each end is on the circle of 6 sizes (or at the end of the line)
        expect(Math.hypot(point[0], point[1])).toBeCloseTo(6 * size, 9);
      }
    }
  }
  const all = [...drawn.minor, ...drawn.major];
  // a line at 5.9 sizes is cut short: half its length is sqrt(6^2 - 5.9^2) = 1.09 sizes
  const at = (axis: "x" | "y", offset: number) =>
    all.find((s) => {
      const o = offsetOf(s)!;
      return o.axis === axis && Math.abs(o.at - offset) < 1e-9;
    })!;
  const short = at("y", -5.9 * size);
  expect(Math.abs(short[1][0] - short[0][0]) / 2).toBeCloseTo(
    Math.sqrt(36 - 5.9 ** 2) * size,
    9,
  );
  const long = at("x", 0);
  expect(Math.abs(long[1][1] - long[0][1]) / 2).toBeCloseTo(6 * size, 9);
  // the lines under 6 sizes: |k| <= 119
  expect(all).toHaveLength(2 * (2 * 119 + 1));
});

test("gridSize: no scene, or a scene with no loft yet, is no size (the step 0.1 m); with lofts it is the size of what the tab draws: the craft (craftSize), or the piece aft (0.351 m, the step 0.02 m)", () => {
  const { session, view, scene, moved } = drawn();
  const place = moved.matrix;
  expect(gridSize(view.parts, null, place)).toBeNaN();
  expect(gridSize(new Map(), scene, place)).toBeNaN();
  expect(gridStep(gridSize(new Map(), scene, place))).toBe(0.1);
  // the boxes of the drawn lofts (their search trees widen them by about 1e-7 m) and the boxes
  // of the arrays
  expect(gridSize(view.parts, scene, place)).toBeCloseTo(
    craftSize(session.scene, session.parts),
    6,
  );
  expect(gridSize(view.parts, scene, place)).toBeCloseTo(1.06, 6);
  // the piece aft of cat_mass: its two parts moved by minus the offset, and its point mass
  const aft = drawn(undefined, "cat_mass", "aft");
  const size = gridSize(aft.view.parts, aft.scene, aft.moved.matrix);
  expect(size).toBeCloseTo(0.3511, 4);
  expect(gridStep(size)).toBe(0.02);
});

test("GridAxes: made again only for a new size; a craft with no size has the step 0.1 m and lines for 2 m; the fade of the material is 3 to 6 sizes and 10 to 30 degrees of the line of sight; the grid lines are transparent and 1 px wide, the axis lines opaque and 1.5 px wide", () => {
  const grid = new GridAxes();
  expect(grid.sync(NaN)).toBe(true);
  expect(grid.step_m).toBe(0.1);
  expect(grid.lines).toBe(2 * (2 * 120 + 1)); // 6 * 2 m / 0.1 m = 120 steps
  expect(grid.segments).toBe(2 * (2 * 119 + 1) + 3);
  expect(grid.fade.from.value).toBe(6); // 3 sizes of 2 m
  expect(grid.fade.to.value).toBe(12);
  // the sines of the two angles of the fade with the line of sight
  expect(grid.fade.sightLow.value).toBeCloseTo(Math.sin(SIGHT_NONE_RAD), 12);
  expect(grid.fade.sightHigh.value).toBeCloseTo(0.5, 12);
  expect(grid.sync(NaN)).toBe(false);
  expect(grid.sync(1.06)).toBe(true);
  expect(grid.step_m).toBe(0.05);
  expect(grid.fade.from.value).toBeCloseTo(3.18, 12);
  expect(grid.fade.to.value).toBeCloseTo(6.36, 12);
  expect(grid.sync(1.06)).toBe(false);
  expect(grid.segments).toBeLessThan(4000);
  expect(grid.group.children.length).toBe(5); // minor, major and the three axes
  // the grid lines are transparent, write no depth and come first of the transparent objects
  for (const name of ["grid", "grid major"]) {
    const lines = grid.group.getObjectByName(name) as unknown as {
      renderOrder: number;
      material: {
        transparent: boolean;
        depthWrite: boolean;
        opacity: number;
        linewidth: number;
      };
    };
    expect(lines.material.linewidth).toBe(1);
    expect(lines.material.transparent).toBe(true);
    expect(lines.material.depthWrite).toBe(false);
    expect(lines.renderOrder).toBe(-1);
    expect(lines.material.opacity).toBe(
      name === "grid" ? GRID_COLOURS.minorAlpha : GRID_COLOURS.majorAlpha,
    );
  }
  // the axis lines are opaque and write depth
  for (const axis of ["x", "y", "z"]) {
    const lines = grid.group.getObjectByName(`axis ${axis}`) as unknown as {
      material: {
        transparent: boolean;
        depthWrite: boolean;
        linewidth: number;
      };
    };
    expect(lines.material.linewidth).toBe(1.5);
    expect(lines.material.transparent).toBe(false);
    expect(lines.material.depthWrite).toBe(true);
  }
  grid.dispose();
});
