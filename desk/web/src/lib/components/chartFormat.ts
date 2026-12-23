// Chart text: axis tick labels as precise as their spacing (one decimal printed "0.3 m, 0.3 m, 0.2 m"
// for ticks 0.05 m apart), and the legend's sample while the cursor is off the plot (the latest).

/** A range uPlot can draw: finite, and its max above its min (on a zero width uPlot 1.6.32 loops
 *  with no end in its axis splits: plotView.follow). */
export function validRange(r: readonly [number, number] | null | undefined): r is [number, number] {
    return r != null && Number.isFinite(r[0]) && Number.isFinite(r[1]) && r[1] > r[0];
}

/** The least width of an automatic y range, as a part of its largest value (no source: far above the
 *  steps of a double, far below what a plot must show). */
const LEAST_WIDTH = 1e-9;
/** Half the width of the range that replaces a narrower one, as a part of its largest value (no source). */
const FLAT_HALF_WIDTH = 1e-5;

/** The automatic y range `r` of uPlot (`uPlot.rangeNum`), made wider when it has almost no width. uPlot
 *  1.6.32 rounds a number with six 9s or 0s in its decimals, so data from 0.9999997 to 1.0000003 give
 *  the range [1, 1]; its axis splits then loop with no end and the tab runs out of memory. */
export function drawableRange(r: readonly [number, number]): [number, number] {
    const [min, max] = r;
    const size = Math.max(Math.abs(min), Math.abs(max));
    if (max - min > LEAST_WIDTH * size) return [min, max];
    const middle = (min + max) / 2;
    return [middle - FLAT_HALF_WIDTH * size, middle + FLAT_HALF_WIDTH * size];
}

/** Decimals that print a tick increment exactly (uPlot's are 1, 2, 2.5 or 5 × 10ⁿ: 0.25 → 2, 5 → 0). */
export function decimalsFor(incr: number): number {
    if (!Number.isFinite(incr) || incr <= 0) return 0;
    const s = String(parseFloat(incr.toPrecision(12)));
    const exp = /e-(\d+)$/.exec(s);
    if (exp) return Number(exp[1]) + (s.slice(0, s.indexOf('e')).split('.')[1]?.length ?? 0);
    return s.split('.')[1]?.length ?? 0;
}

/** A y axis's tick labels with their unit: distinct for distinct ticks, never "-0". */
export function tickLabels(splits: readonly (number | null)[], incr: number, unit: string): string[] {
    const d = decimalsFor(incr);
    return splits.map((v) => {
        if (v == null) return '';
        const s = (Math.abs(v) < 0.5 * 10 ** -d ? 0 : v).toFixed(d);
        return unit ? `${s} ${unit}` : s;
    });
}

/** The legend's sample while the cursor is off the plot: the latest (−1: none yet). */
export const latestIndex = (data: readonly (readonly unknown[])[]): number => (data[0]?.length ?? 0) - 1;
