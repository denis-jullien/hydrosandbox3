// The sign of each ring of gyration (page redesign 13.2): its colour (a token of theme.css)
// and its dash. The view draws ring `k` with sign `k` (mass_marks.ts), and the Mass card shows
// the same sign beside the row of axis `k + 1` (panels/MassTotals.svelte): a person matches a
// ring with its row. The order is the order of the axes in the `scene` message. A sign says
// "axis 1, 2 or 3" and nothing else: two equal principal values give axes that are not unique
// in their plane.
//
// The dash is a share of the ring, not a length on the screen: the ring has `periods` equal
// periods, and `arcs` gives the drawn parts of one period (start and end, 0 to 1). So the three
// dashes differ by their form at each zoom: a full line, equal dashes, a long dash and a dot.

/** The drawn parts of one period of a dash (start and end, as shares of the period, in
 *  order). The first drawn part starts at 0. */
export type Dash = {
  periods: number;
  arcs: readonly (readonly [number, number])[];
};

/** The sign of a ring: the token of its colour and its dash. */
export type RingSign = { token: string; dash: Dash };

export const RING_SIGNS: readonly [RingSign, RingSign, RingSign] = [
  { token: "--gyration-1", dash: { periods: 1, arcs: [[0, 1]] } },
  { token: "--gyration-2", dash: { periods: 72, arcs: [[0, 0.6]] } },
  {
    token: "--gyration-3",
    dash: {
      periods: 36,
      arcs: [
        [0, 0.56],
        [0.72, 0.84],
      ],
    },
  },
];

/** The share of a ring that `dash` draws (1 for a full line). */
export function drawnShare(dash: Dash): number {
  return dash.arcs.reduce((sum, [start, end]) => sum + (end - start), 0);
}

/** `dash` as the value of `stroke-dasharray` of an SVG line, for a period of `period` units:
 *  the lengths of each drawn part and of the gap after it. "none" for a full line. */
export function dashArray(dash: Dash, period: number): string {
  if (drawnShare(dash) >= 1) return "none";
  const lengths: number[] = [];
  dash.arcs.forEach(([start, end], k) => {
    const next = k + 1 < dash.arcs.length ? dash.arcs[k + 1][0] : 1;
    lengths.push((end - start) * period, (next - end) * period);
  });
  return lengths.map((v) => Number(v.toFixed(2))).join(" ");
}
