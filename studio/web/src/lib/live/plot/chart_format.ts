// copied from fcs-webgui controller-view d4365cf, src/lib/components/chartFormat.ts
// Chart text: axis tick labels as precise as their spacing (one decimal printed "0.3 m, 0.3 m, 0.2 m"
// for ticks 0.05 m apart), and the legend's sample while the cursor is off the plot (the latest).

/** Decimals that print a tick increment exactly (uPlot's are 1, 2, 2.5 or 5 × 10ⁿ: 0.25 → 2, 5 → 0). */
export function decimalsFor(incr: number): number {
  if (!Number.isFinite(incr) || incr <= 0) return 0;
  const s = String(parseFloat(incr.toPrecision(12)));
  const exp = /e-(\d+)$/.exec(s);
  if (exp)
    return (
      Number(exp[1]) + (s.slice(0, s.indexOf("e")).split(".")[1]?.length ?? 0)
    );
  return s.split(".")[1]?.length ?? 0;
}

/** A y axis's tick labels with their unit: distinct for distinct ticks, never "-0". */
export function tickLabels(
  splits: readonly (number | null)[],
  incr: number,
  unit: string,
): string[] {
  const d = decimalsFor(incr);
  return splits.map((v) => {
    if (v == null) return "";
    const s = (Math.abs(v) < 0.5 * 10 ** -d ? 0 : v).toFixed(d);
    return unit ? `${s} ${unit}` : s;
  });
}

/** The legend's sample while the cursor is off the plot: the latest (−1: none yet). */
export const latestIndex = (data: readonly ArrayLike<unknown>[]): number =>
  (data[0]?.length ?? 0) - 1;

/** The width of a y axis of the live desk, CSS pixels: its longest tick label (`measure` gives
 *  the width of a text in the font of the axis), the tick and the gap, and at least `least`.
 *  A fixed width cut the sign of "-0.05010" (seen on the Flight card). */
export function axisWidth(
  values: readonly string[] | null | undefined,
  measure: (text: string) => number,
  extra: number,
  least: number,
): number {
  let widest = 0;
  for (const text of values ?? []) widest = Math.max(widest, measure(text));
  return Math.max(least, Math.ceil(widest + extra));
}
