// The grid and the three axis lines of the view (design 5 of the view tools): square cells on
// the plane z = 0 of the body axes and three lines from the origin along +x, +y and +z.
//
// The grid. The origin is a crossing of two lines: each line is at a whole count of steps from
// the origin, and the axes x and y lie on lines. The step is the value of the series 1, 2, 5
// times a power of ten that is nearest (in log) to a twentieth of the size of the craft. Each
// tenth line from the origin is a heavy line. The lines go to 6 sizes from the origin or more
// (400 steps at most). They fade: the full line colour to 3 sizes from the origin, the colour
// of the view ground from 6 sizes, a straight line between (`gridFade`). The distance of a
// point for the fade is the larger of |x| and |y| (a square, as the cells): then the fade is a
// straight line along each piece of a line (`gridPieces`), and the GPU mixes the colours of the
// two ends of a piece with no error (lines.ts, a graded batch). A piece at 6 sizes or more has
// the colour of the ground: it is not drawn. Thus the edge of the grid is never seen as an
// edge, in each view.
//
// The axis lines are 0.6 of the size long, in the colours of the body axes (theme.css), and do
// not fade.
//
// Depth: the lines are opaque and write depth, as a loft does. Thus a loft hides the grid behind
// it and the grid hides a loft behind it, and the transparent objects (the faint lofts, the
// ghost of a reference) blend over or under each line in the right order. The axis lines are
// drawn after the grid: on the line x = 0 or y = 0 of the grid, the axis colour wins. The mass
// marks have no depth test and are drawn last: they stay over the grid.
//
// The page computes no number of the craft: the step is a placement of a drawing. The grid is
// not in the pick (pick.ts) and not in a fit (boxes.ts): it is in its own group, not in the
// group of the craft. `shownOf(...).grid` (show.ts) says if it shows.
import { Color, Group, type ColorRepresentation } from "three/webgpu";
import { AXIS_COLOURS, type AxisColours } from "./axes.ts";
import type { Vec3 } from "./camera.ts";
import { LineBatch } from "./lines.ts";

/** A segment from its first point to its second, in body axes, metres. */
export type Segment = [Vec3, Vec3];
/** A piece of a grid line with the fade (`gridFade`) at its two ends. */
export type FadedPiece = { segment: Segment; fade: [number, number] };

/** The grid reaches this many sizes of the craft from the origin, or more. */
const REACH = 6;
/** The fade starts at this many sizes from the origin and ends at REACH. */
const FADE_FROM = 3;
/** The most steps on each side of the origin. */
const MOST_STEPS = 400;
/** The step of a craft with no size (no scene), metres. */
const NO_SIZE_STEP_M = 0.1;
/** The size of the lines of a craft with no size (no scene), metres. */
export const NO_SIZE_M = 2;
/** The length of an axis line, a fraction of the size. */
const AXIS_LENGTH = 0.6;
/** The draw order of the axis lines: after the grid lines (1). */
const AXIS_ORDER = 2;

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

/** The fade of the grid at the distance `distance_m` from the origin: 1 (the full line colour)
 *  to 3 times `size_m`, 0 (the colour of the view ground) from 6 times `size_m`, a straight
 *  line between. */
export function gridFade(distance_m: number, size_m: number): number {
  const from = FADE_FROM * size_m;
  const to = REACH * size_m;
  if (distance_m <= from) return 1;
  if (distance_m >= to) return 0;
  return (to - distance_m) / (to - from);
}

/** The lines of `gridLines` cut in pieces for the fade. The distance of a point is the larger
 *  of |x| and |y|. A line at the offset c (|c| under 6 sizes) has three pieces: the middle
 *  piece, from -a to a with a = the larger of 3 sizes and |c| (one fade: that of |c|), and one
 *  piece from a to 6 sizes on each side (the fade goes to 0 in a straight line). A line at 6
 *  sizes or more has no piece. The pieces stop at the end of the line. */
export function gridPieces(
  step_m: number,
  size_m: number,
): { minor: FadedPiece[]; major: FadedPiece[] } {
  const { minor, major } = gridLines(step_m, size_m);
  const cut = (lines: Segment[]) =>
    lines.flatMap((line) => piecesOf(line, size_m));
  return { minor: cut(minor), major: cut(major) };
}

function piecesOf([start, end]: Segment, size_m: number): FadedPiece[] {
  // `along`: the axis of the line (0: x, 1: y); the other coordinate is its offset
  const along = start[1] === end[1] ? 0 : 1;
  const offset = Math.abs(start[1 - along]);
  const fadeOffset = gridFade(offset, size_m);
  if (fadeOffset <= 0) return [];
  const half = Math.max(Math.abs(start[along]), Math.abs(end[along]));
  const a = Math.min(half, Math.max(FADE_FROM * size_m, offset));
  const b = Math.min(half, REACH * size_m);
  const point = (v: number): Vec3 => {
    const p: [number, number, number] = [0, 0, 0];
    p[along] = v;
    p[1 - along] = start[1 - along];
    return p;
  };
  const pieces: FadedPiece[] = [];
  if (a > 0)
    pieces.push({
      segment: [point(-a), point(a)],
      fade: [fadeOffset, fadeOffset],
    });
  if (b > a) {
    const fa = gridFade(a, size_m);
    const fb = gridFade(b, size_m);
    pieces.push({ segment: [point(a), point(b)], fade: [fa, fb] });
    pieces.push({ segment: [point(-b), point(-a)], fade: [fb, fa] });
  }
  return pieces;
}

/** The three axis lines: from the origin, 0.6 of `size_m` long, along +x, +y and +z of the body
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

/** The colours of the grid and of the axis lines. */
export type GridColours = {
  minor: string;
  major: string;
  /** The view ground: the colour of a line at the end of its fade. */
  ground: string;
  axes: AxisColours;
};

/** The colours with no page (the tests): the tokens `--grid-minor`, `--grid-major`,
 *  `--view-background` and the axes of theme.css (theme.test.ts checks it). */
export const GRID_COLOURS: GridColours = {
  minor: "#b8c2cd",
  major: "#7d8a99",
  ground: "#eef1f4",
  axes: AXIS_COLOURS,
};

/** The drawn grid and axis lines, in body axes. `sync` makes them again only for a new size. */
export class GridAxes {
  /** The group of the grid and of the axis lines: the layer `grid` sets its `visible` flag
   *  (show.ts, `applyShown`). */
  readonly group = new Group();
  /** The size that the step comes from (NaN: no size), the step, the count of lines of the
   *  grid and the count of segments that are drawn (the pieces of the lines and the axes). */
  size_m = NaN;
  step_m = NO_SIZE_STEP_M;
  lines = 0;
  segments = 0;
  private readonly minor: LineBatch;
  private readonly major: LineBatch;
  private readonly axes: LineBatch[];
  private made = false;

  constructor(private readonly colours: GridColours = GRID_COLOURS) {
    this.group.name = "grid and axes";
    // a graded batch: the colour of each end of each piece, times white
    this.minor = new LineBatch("grid", "#ffffff", true);
    this.major = new LineBatch("grid_major", "#ffffff", true);
    this.axes = (["x", "y", "z"] as const).map((axis) => {
      const batch = new LineBatch("axis", colours.axes[axis]);
      batch.lines.name = `axis ${axis}`;
      batch.lines.renderOrder = AXIS_ORDER;
      return batch;
    });
    for (const batch of [this.minor, this.major, ...this.axes])
      this.group.add(batch.lines);
  }

  /** Make the grid and the axis lines for the size of the craft `size_m` (not finite or not
   *  positive: no size, the step 0.1 m and the lines of a craft of 2 m). True when they
   *  changed. */
  sync(size_m: number): boolean {
    if (this.made && Object.is(size_m, this.size_m)) return false;
    this.made = true;
    this.size_m = size_m;
    const size = usable(size_m) ? size_m : NO_SIZE_M;
    this.step_m = gridStep(size_m);
    const { minor, major } = gridLines(this.step_m, size);
    this.lines = minor.length + major.length;
    const pieces = gridPieces(this.step_m, size);
    this.segments = 3;
    for (const [batch, list, colour] of [
      [this.minor, pieces.minor, this.colours.minor],
      [this.major, pieces.major, this.colours.major],
    ] as const) {
      batch.set(...arraysOf(list, colour, this.colours.ground));
      this.segments += list.length;
    }
    axisLines(size).forEach((segment, k) =>
      this.axes[k].set(new Float32Array(segment.flat())),
    );
    return true;
  }

  dispose(): void {
    for (const batch of [this.minor, this.major, ...this.axes]) batch.dispose();
    this.group.removeFromParent();
  }
}

/** The points and the colours (linear) of the pieces for a graded batch: the colour at an end
 *  is the ground mixed toward `line` by the fade there. */
function arraysOf(
  pieces: readonly FadedPiece[],
  line: ColorRepresentation,
  ground: ColorRepresentation,
): [Float32Array, Float32Array] {
  const points = new Float32Array(pieces.length * 6);
  const colours = new Float32Array(pieces.length * 6);
  const full = new Color(line);
  const base = new Color(ground);
  const mixed = new Color();
  pieces.forEach(({ segment, fade }, k) => {
    for (let end = 0; end < 2; end += 1) {
      points.set(segment[end], 6 * k + 3 * end);
      mixed.copy(base).lerp(full, fade[end]);
      colours.set([mixed.r, mixed.g, mixed.b], 6 * k + 3 * end);
    }
  });
  return [points, colours];
}
