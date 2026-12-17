// The grid and the three axis lines of the view (design 5 of the view tools): square cells on
// the plane z = 0 of the body axes and three lines from its origin along +x, +y and +z. The
// group is not moved (the root of the stage has the body axes), but in the tab of a source
// file: there it has the axes of the file (`place`, view/source_view.ts).
//
// The grid. The origin is a crossing of two lines: each line is at a whole count of steps from
// the origin, and the axes x and y lie on lines. The step is the value of the series 1, 2, 5
// times a power of ten that is nearest (in log) to a twentieth of the size of the craft. Each
// tenth line from the origin is a heavy line. The lines go to 6 sizes from the origin or more
// (400 steps at most: `gridLines`). The lines are transparent: one dark tone (`--grid-line`)
// with an alpha (`--grid-minor-alpha`, `--grid-major-alpha`), so that a line over a part only
// tints it. They fade: the full alpha to 3 sizes from the origin, alpha 0 from 6 sizes, a
// straight line between (`gridFade`). The distance is from the origin in the plane (round).
// They fade also where the person looks along the plane (`gridSightFade`): there the lines
// are near to each other on the screen and make a dark band. A point of the plane has the full
// alpha when the line of sight to it is 30 degrees or more from the plane, and alpha 0 at 10
// degrees or less. Thus the grid goes out before the horizon. In a view along the plane (Side,
// Front, Back) the orthographic camera draws no grid line; the perspective camera draws only
// the lines near the camera, and they are faint. The material works the two fades out for
// each drawn point from its own place, in the fragment stage (lines.ts, `PlaneFade`), with the
// numbers of this file (the constructor and `sync` set them). The place is right also where
// the camera plane cuts a line (lines.ts, `placeAlong`). A line is cut at the circle of 6
// sizes, and a line wholly out of it is not drawn (`gridDrawn`). Thus the edge of the grid is
// never seen as an edge, in each view.
//
// The axis lines are a quarter of the size long and 1.5 px wide, in the colours of the body
// axes (theme.css), and do not fade: they mark the origin and the three directions, and they
// stay near the origin (a long line goes across the craft and to the edge of the window).
//
// Depth and order: the grid lines have the depth test and write no depth. They are drawn after
// the opaque objects (an opaque loft in front of the plane hides them; one behind the plane is
// tinted by them) and first of the transparent objects (GRID_ORDER = -1: before the faint
// lofts, order 0, the lattice, 2, and the ghost of a reference, 3); a transparent object then
// blends over the grid, also where the grid is in front of it (faint objects: the eye does not
// see the order). The axis lines are opaque and write depth, as before: a loft in front of them
// hides them, and they hide the grid behind them. The grid lines are pushed back a little in
// depth (a polygon offset): on the line x = 0 or y = 0 of the grid, at the same depth as an
// axis line, the depth test keeps the grid line off the axis line. The mass marks have no
// depth test and are drawn last: they stay over the grid.
//
// The page computes no number of the craft: the step is a placement of a drawing. The grid is
// not in the pick (pick.ts) and not in a fit (boxes.ts): it is in its own group, not in the
// group of the craft. `shownOf(...).grid` (show.ts) says if it shows.
import { Group, Matrix4, Vector3 } from "three/webgpu";
import { AXIS_COLOURS, type AxisColours } from "./axes.ts";
import type { Vec3 } from "./camera.ts";
import { LineBatch, PlaneFade } from "./lines.ts";
import { loftBoxes, sizeOf } from "./mass_marks.ts";
import type { PartObjects } from "./parts.ts";
import type { CraftScene } from "./sets.ts";

/** A segment from its first point to its second, in body axes, metres. */
export type Segment = [Vec3, Vec3];

/** The grid reaches this many sizes of the craft from the origin, or more. */
const REACH = 6;
/** The fade starts at this many sizes from the origin and ends at REACH. */
const FADE_FROM = 3;
/** The most steps on each side of the origin. */
const MOST_STEPS = 400;
/** The step of a craft with no size (no scene or no loft yet), metres. */
const NO_SIZE_STEP_M = 0.1;
/** The size of the lines of a craft with no size (no scene or no loft yet), metres. */
export const NO_SIZE_M = 2;
/** The fade with the line of sight: alpha 0 at this angle between the line of sight and the
 *  plane or less, the full alpha from SIGHT_FULL_RAD. */
export const SIGHT_NONE_RAD = (10 * Math.PI) / 180;
export const SIGHT_FULL_RAD = (30 * Math.PI) / 180;
/** The length of an axis line, a fraction of the size. */
const AXIS_LENGTH = 0.25;
/** The draw order of the axis lines in the opaque list. */
const AXIS_ORDER = 2;
/** The draw order of the grid lines: the first of the transparent objects. */
export const GRID_ORDER = -1;

/** The size of what the view draws for its grid, metres (`sizeOf` of mass_marks.ts): the lofts of
 *  the drawn parts and the marks of the scene. With no scene, or with a scene and no loft yet (at
 *  the open, the scene comes before the parts), it has no size: NaN, so the step is 0.1 m from the
 *  start (not 5 mm for a moment). */
export function gridSize(
  parts: ReadonlyMap<string, Pick<PartObjects, "loft">>,
  scene: CraftScene | null,
): number {
  if (scene === null || parts.size === 0) return NaN;
  return sizeOf(loftBoxes(parts), scene);
}

/** True for a size that the grid can use: finite and positive. */
const usable = (size_m: number) => Number.isFinite(size_m) && size_m > 0;

/** The value `v` of the series 1, 2, 5 times a power of ten for which
 *  |log(v) - log(size_m / 20)| is least. A size that is not finite or not positive gives 0.1. */
export function gridStep(size_m: number): number {
  if (!usable(size_m)) return NO_SIZE_STEP_M;
  const wanted = size_m / 20;
  const power = Math.floor(Math.log10(wanted));
  let best = NO_SIZE_STEP_M;
  let off = Infinity;
  for (const p of [power - 1, power, power + 1])
    for (const m of [1, 2, 5]) {
      // m / 10^-p for a negative power: 5 / 1e5 is the number 0.00005 (5 * 1e-5 is not)
      const v = p >= 0 ? m * 10 ** p : m / 10 ** -p;
      const d = Math.abs(Math.log(v) - Math.log(wanted));
      if (d < off) {
        off = d;
        best = v;
      }
    }
  return Number.isFinite(best) && best > 0 ? best : NO_SIZE_STEP_M;
}

/** The count of steps on each side of the origin: the least whole count n for which
 *  n * step_m is 6 times size_m or more, 400 at most and 1 at least. */
function stepsOf(step_m: number, size_m: number): number {
  const n = Math.ceil((REACH * size_m) / step_m - 1e-9);
  return Number.isFinite(n) ? Math.min(MOST_STEPS, Math.max(1, n)) : MOST_STEPS;
}

/** The lines of the grid on z = 0, parallel to x and to y, each at k * step_m from the origin
 *  for a whole k from -n to n (n: `stepsOf`), each from -n to n steps long. A line with k a
 *  multiple of 10 is major. */
export function gridLines(
  step_m: number,
  size_m: number,
): { minor: Segment[]; major: Segment[] } {
  const n = stepsOf(step_m, size_m);
  const end = n * step_m;
  const minor: Segment[] = [];
  const major: Segment[] = [];
  for (let k = -n; k <= n; k += 1) {
    const at = k * step_m;
    const lines = k % 10 === 0 ? major : minor;
    lines.push([
      [-end, at, 0],
      [end, at, 0],
    ]); // parallel to x
    lines.push([
      [at, -end, 0],
      [at, end, 0],
    ]); // parallel to y
  }
  return { minor, major };
}

/** The fade of the grid at the distance `distance_m` from the origin (a factor of the alpha): 1
 *  to 3 times `size_m`, 0 (alpha 0: nothing drawn) from 6 times `size_m`, a straight
 *  line between. */
export function gridFade(distance_m: number, size_m: number): number {
  const from = FADE_FROM * size_m;
  const to = REACH * size_m;
  if (distance_m <= from) return 1;
  if (distance_m >= to) return 0;
  return (to - distance_m) / (to - from);
}

/** The fade at the place (x_m, y_m) of the plane: `gridFade` of its distance from the origin.
 *  The material of the grid works out the same for each drawn point (lines.ts, `PlaneFade`). */
export function gridFadeAt(x_m: number, y_m: number, size_m: number): number {
  return gridFade(Math.hypot(x_m, y_m), size_m);
}

/** The fade of the grid at a point that the person sees at the angle `angle_rad` between the
 *  line of sight and the plane (a factor of the alpha): 0 to 10 degrees, 1 from 30 degrees, a
 *  straight line in the sine of the angle between. The side of the plane does not count. The
 *  material of the grid works out the same for each drawn point (lines.ts, `PlaneFade`). */
export function gridSightFade(angle_rad: number): number {
  const low = Math.sin(SIGHT_NONE_RAD);
  const high = Math.sin(SIGHT_FULL_RAD);
  const fade = (Math.abs(Math.sin(angle_rad)) - low) / (high - low);
  return Math.min(1, Math.max(0, fade));
}

/** The drawn lines: the lines of `gridLines` cut at the circle of 6 sizes about the origin. A
 *  line at 6 sizes or more from the origin is not drawn (its alpha would be 0). */
export function gridDrawn(
  step_m: number,
  size_m: number,
): { minor: Segment[]; major: Segment[] } {
  const reach = REACH * size_m;
  const cut = (lines: Segment[]): Segment[] =>
    lines.flatMap(([start, end]) => {
      // `along`: the axis of the line (0: x, 1: y); the other coordinate is its offset
      const along = start[1] === end[1] ? 0 : 1;
      const offset = start[1 - along];
      if (Math.abs(offset) >= reach) return [];
      const half = Math.min(
        Math.max(Math.abs(start[along]), Math.abs(end[along])),
        Math.sqrt(reach * reach - offset * offset),
      );
      const point = (v: number): Vec3 =>
        along === 0 ? [v, offset, 0] : [offset, v, 0];
      return [[point(-half), point(half)] as Segment];
    });
  const { minor, major } = gridLines(step_m, size_m);
  return { minor: cut(minor), major: cut(major) };
}

/** The three axis lines: from the origin, 0.25 of `size_m` long, along +x, +y and +z of the body
 *  axes. */
export function axisLines(size_m: number): [Segment, Segment, Segment] {
  const l = AXIS_LENGTH * size_m;
  return [
    [
      [0, 0, 0],
      [l, 0, 0],
    ],
    [
      [0, 0, 0],
      [0, l, 0],
    ],
    [
      [0, 0, 0],
      [0, 0, l],
    ],
  ];
}

/** The words of the step in the foot line: `grid 0.1 m`, `grid 5 mm` under 0.01 m. The digits
 *  have no exponent. */
export function gridText(step_m: number): string {
  const digits = (v: number) =>
    v.toLocaleString("en-US", {
      useGrouping: false,
      maximumSignificantDigits: 6,
    });
  return step_m < 0.01
    ? `grid ${digits(step_m * 1000)} mm`
    : `grid ${digits(step_m)} m`;
}

/** The colours of the grid and of the axis lines: the tone of the grid lines, the alpha of a
 *  thin and of a heavy line (0 to 1), the colours of the axes. */
export type GridColours = {
  line: string;
  minorAlpha: number;
  majorAlpha: number;
  axes: AxisColours;
};

/** The colours with no page (the tests): the tokens `--grid-line`, `--grid-minor-alpha`,
 *  `--grid-major-alpha` and the axes of theme.css (theme.test.ts checks it). */
export const GRID_COLOURS: GridColours = {
  line: "#1b2430",
  minorAlpha: 0.07,
  majorAlpha: 0.15,
  axes: AXIS_COLOURS,
};

/** The drawn grid and axis lines, in body axes. `sync` makes them again only for a new size. */
export class GridAxes {
  /** The group of the grid and of the axis lines: the layer `grid` sets its `visible` flag
   *  (show.ts, `applyShown`). */
  readonly group = new Group();
  /** The fade of the two batches of the grid lines (3 to 6 sizes from the origin; 10 to 30
   *  degrees between the line of sight and the plane). */
  readonly fade = new PlaneFade();
  /** The size that the step comes from (NaN: no size), the step, the count of lines of the
   *  grid and the count of segments that are drawn (the cut lines and the three axes). */
  size_m = NaN;
  step_m = NO_SIZE_STEP_M;
  lines = 0;
  segments = 0;
  private readonly minor: LineBatch;
  private readonly major: LineBatch;
  private readonly axes: LineBatch[];
  private made = false;
  private start = new Vector3();

  constructor(colours: GridColours = GRID_COLOURS) {
    this.group.name = "grid and axes";
    this.fade.sightLow.value = Math.sin(SIGHT_NONE_RAD);
    this.fade.sightHigh.value = Math.sin(SIGHT_FULL_RAD);
    this.minor = new LineBatch("grid", colours.line, this.fade);
    this.major = new LineBatch("grid", colours.line, this.fade);
    this.minor.material.opacity = colours.minorAlpha;
    this.major.material.opacity = colours.majorAlpha;
    this.major.lines.name = "grid major";
    for (const batch of [this.minor, this.major]) {
      batch.lines.renderOrder = GRID_ORDER;
      // pushed back a little in depth: the axis lines x and y lie on the grid lines y = 0 and
      // x = 0, at the same depth
      batch.material.polygonOffset = true;
      batch.material.polygonOffsetFactor = 1;
      batch.material.polygonOffsetUnits = 4;
    }
    this.axes = (["x", "y", "z"] as const).map((axis) => {
      const batch = new LineBatch("body_axis", colours.axes[axis]);
      batch.lines.name = `axis ${axis}`;
      batch.lines.renderOrder = AXIS_ORDER;
      return batch;
    });
    for (const batch of [this.minor, this.major, ...this.axes])
      this.group.add(batch.lines);
  }

  /** Make the grid and the axis lines for the size of the craft `size_m` (`gridSize`; not
   *  finite or not positive: no size, the step 0.1 m and the lines of a craft of 2 m). True when
   *  they changed. */
  sync(size_m: number): boolean {
    if (this.made && Object.is(size_m, this.size_m)) return false;
    this.made = true;
    this.size_m = size_m;
    const size = usable(size_m) ? size_m : NO_SIZE_M;
    this.step_m = gridStep(size_m);
    const { minor, major } = gridLines(this.step_m, size);
    this.lines = minor.length + major.length;
    const drawn = gridDrawn(this.step_m, size);
    this.minor.set(new Float32Array(drawn.minor.flat(2)));
    this.major.set(new Float32Array(drawn.major.flat(2)));
    this.segments = drawn.minor.length + drawn.major.length + 3;
    this.fade.from.value = FADE_FROM * size;
    this.fade.to.value = REACH * size;
    const axes = axisLines(size);
    axes.forEach((segment, k) =>
      this.axes[k].set(new Float32Array(segment.flat())),
    );
    this.start = new Vector3(...axes[0][0]);
    return true;
  }

  /** Put the grid and the axis lines in the axes `matrix` (from those axes to the body axes;
   *  the tab of a source file, view/source_view.ts), or back in the body axes (null). True when
   *  it changed. The fade of the grid is in the axes of the group: it follows. */
  place(matrix: Matrix4 | null): boolean {
    const to = matrix ?? new Matrix4();
    if (this.group.matrix.equals(to)) return false;
    this.group.matrixAutoUpdate = false;
    this.group.matrix.copy(to);
    this.group.matrixWorldNeedsUpdate = true;
    return true;
  }

  /** The place in view axes (the world of the stage) where the three axis lines start (a test
   *  hook: the origin of the body axes, or of the axes of `place`). The world matrices must be
   *  current. */
  axisStart(): Vector3 {
    return this.axes[0].lines.localToWorld(this.start.clone());
  }

  dispose(): void {
    for (const batch of [this.minor, this.major, ...this.axes]) batch.dispose();
    this.group.removeFromParent();
  }
}
