// The panel of a source file as data (SourcePanel.svelte, SourceCurves.svelte): which held
// `source` the page draws, the words of a source that it does not draw, the rows of a curve of
// one element, the points of a section, the words of an element, and the lines of the SVG
// drawings. The worker makes each number of a curve and of a section (the job `sources`,
// studio/server/hydrosandbox_studio/sources.py) and the digest of each source of the craft
// (`OutsideFile.source`); the page compares two digests and places the numbers in a box to
// draw them. The functions are pure.
import type {
  Arrays,
  JobMessage,
  SourceElement,
  SourceMade,
  SourceSection,
} from "#lib/link/protocol.ts";
import type { SourceData, Shown } from "#lib/link/session.svelte.ts";

/** A source that the job `sources` made, with its arrays: the drawings read it. */
export type MadeSource = { message: SourceMade; arrays: Arrays };

/** What the panel of a file shows of its `source`: the curves (`made`); or no curve, with
 *  words: the curves are made again (`waits`: a job `sources` of the file waits or runs), the
 *  job was stopped, or it failed for this file (the message of the server). */
export type SourceState =
  | { state: "made"; source: MadeSource }
  | { state: "made again"; waits: boolean }
  | { state: "stopped" }
  | { state: "failed"; message: string };

/** The state of the source of the file `file` (its shown path). A held `source` is of the
 *  craft shown only when the craft came on the link now, the source came on the link now too,
 *  and its digest is the `source` of the file in the craft: else the curves are made again
 *  (an old curve or an old origin of the file is not drawn). A `source` with the error kind
 *  `Stopped` is `stopped`; one with another error is `failed`. */
export function sourceStateOf(
  shown: Shown,
  sources: ReadonlyMap<string, SourceData>,
  jobs: readonly JobMessage[],
  file: string,
): SourceState {
  const entry = shown.craft?.files.find((each) => each.shown === file);
  const held = sources.get(file);
  if (
    entry === undefined ||
    held === undefined ||
    !shown.craftOfThisLink ||
    !held.current ||
    held.message.digest !== entry.source
  ) {
    const waits = jobs.some(
      (job) =>
        job.name === "sources" &&
        (job.state === "waiting" || job.state === "running") &&
        job.things.includes(`files.${file}`),
    );
    return { state: "made again", waits };
  }
  const { message } = held;
  if ("error" in message)
    return message.error.kind === "Stopped"
      ? { state: "stopped" }
      : { state: "failed", message: message.error.message };
  return { state: "made", source: { message, arrays: held.arrays } };
}

/** The made `source` message of `state`, or null (the grid then stays in body axes). */
export function madeSourceOf(state: SourceState): SourceMade | null {
  return state.state === "made" ? state.source.message : null;
}

/** The words of the panel for a source that is not drawn, or null for a made one. */
export function sourceWords(state: SourceState): string | null {
  const again = "A change of the file or of its parts makes the curves again";
  switch (state.state) {
    case "made":
      return null;
    case "made again":
      return state.waits
        ? "the curves and the axes of the file are made again: they wait for the job sources"
        : "the curves and the axes of the file are made again";
    case "stopped":
      return `the job sources was stopped: no curves. ${again}`;
    case "failed":
      return `the job sources failed for this file: ${state.message}. ${again}`;
  }
}

/** The names of the arrays of the curves along the span. */
export type CurveName = "chord_m" | "sweep_m" | "twist_deg" | "section";

/** The four curves of a `.foil` file, in their order, with their words and their units. */
export const CURVES: readonly {
  name: CurveName;
  label: string;
  unit: string;
}[] = [
  { name: "chord_m", label: "chord", unit: "m" },
  { name: "sweep_m", label: "sweep", unit: "m" },
  { name: "twist_deg", label: "twist", unit: "deg" },
  { name: "section", label: "section", unit: "index" },
];

/** A box of a drawing, CSS pixels. */
export type Box = { w: number; h: number };

/** The rows of the curve `name` of `element`: the span places and the values (rows `first` to
 *  `first + count` of the arrays of the source; no copy). */
export function curveOf(
  source: MadeSource,
  element: SourceElement,
  name: CurveName,
): { span: ArrayLike<number>; values: ArrayLike<number> } {
  const rows = (array: ArrayLike<number> | undefined) =>
    array === undefined
      ? new Float32Array(0)
      : (array as Float32Array).subarray(
          element.first,
          element.first + element.count,
        );
  return {
    span: rows(source.arrays.span_m),
    values: rows(source.arrays[name]),
  };
}

/** The words of an element: the part that uses it, or `not used by a part`. */
export function elementWords(element: SourceElement): string {
  return element.part ?? "not used by a part";
}

/** The points of a section: its upper points, then its lower points, as x0, y0, x1, y1, ...
 *  (unit chord; no copy). */
export function sectionPoints(
  source: MadeSource,
  section: SourceSection,
): ArrayLike<number> {
  const all = source.arrays.section_points as Float32Array | undefined;
  if (all === undefined) return new Float32Array(0);
  return all.subarray(2 * section.first, 2 * (section.first + section.count));
}

/** The smallest and the largest value of `values` (Infinity and -Infinity for no value). A
 *  range of zero width is given as it is: `curvePaths` draws a line of one value at the middle
 *  of the box. */
function rangeOf(values: Iterable<number>): { low: number; high: number } {
  let low = Infinity;
  let high = -Infinity;
  for (const value of values) {
    low = Math.min(low, value);
    high = Math.max(high, value);
  }
  return { low, high };
}

/** The SVG lines of the curve `name` in the box `box`: one line for each element of a part
 *  (x: the span place, from the left; y: the value, up), and the range of the values of all of
 *  them (`low`, `high`). No element of a part: no line. */
export function curvePaths(
  source: MadeSource,
  name: CurveName,
  box: Box,
): {
  lines: { element: SourceElement; d: string }[];
  low: number;
  high: number;
} {
  const used = source.message.elements.filter((each) => each.part !== null);
  const curves = used.map((element) => curveOf(source, element, name));
  const values = rangeOf(curves.flatMap((curve) => Array.from(curve.values)));
  const span = rangeOf(curves.flatMap((curve) => Array.from(curve.span)));
  const wide = (r: { low: number; high: number }) =>
    r.high > r.low ? r.high - r.low : 1;
  const x = (v: number) => ((v - span.low) / wide(span)) * box.w;
  const y = (v: number) =>
    values.high > values.low
      ? box.h - ((v - values.low) / wide(values)) * box.h
      : box.h / 2;
  const lines = used.map((element, k) => {
    const { span: s, values: v } = curves[k];
    const points = Array.from(
      { length: v.length },
      (_, i) => `${x(s[i]).toFixed(2)} ${y(v[i]).toFixed(2)}`,
    );
    return { element, d: `M${points.join("L")}` };
  });
  return { lines, low: values.low, high: values.high };
}

/** The SVG path of a section (`sectionPoints`) in the box `box`: x along the chord from the
 *  left, y up, one scale for both, the chord line at the middle of the box. Two lines: the
 *  first `upper` points (the upper side, `SourceSection.upper` of the server), then the
 *  others (the lower side). */
export function sectionPath(
  points: ArrayLike<number>,
  upper: number,
  box: Box,
): string {
  const scale = box.w;
  let d = "";
  for (let k = 0; k + 1 < points.length; k += 2) {
    const start = k === 0 || k === 2 * upper;
    d += `${start ? "M" : "L"}${(points[k] * scale).toFixed(2)} ${(box.h / 2 - points[k + 1] * scale).toFixed(2)}`;
  }
  return d;
}
