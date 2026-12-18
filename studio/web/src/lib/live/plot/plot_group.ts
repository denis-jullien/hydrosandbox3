// copied from fcs-webgui controller-view d4365cf, src/lib/workspace/plotGroup.ts
// A plot card as it shows: its title, its series and their chart configuration.
//
// The live desk (design 8.3): a card has fixed series in slice 1 (the Flight card); the names
// are the channel names of protocol 6 (`<topic>:<field path>`, `live_samples`), and the samples
// of a channel are its ring in `LiveState` (live/state.svelte.ts). The `*` patterns and the
// colour list of fcs-webgui are of slice 2 (the plot editor) and are left out: each chart
// shows one series in the accent of the page. The colours of a chart come from the tokens of
// theme.css (uPlot draws on a canvas: it cannot read a CSS variable).
import type uPlot from "uplot";
import type { LiveState, Ring } from "#lib/live/state.svelte.ts";

/** A series of a card: its channel name, its label and its unit. `bandWith`: the key of a
 *  series to fill a band to. */
export type PlotSeries = {
  key: string;
  label: string;
  unit: string;
  bandWith?: string;
};

/** A card: its name (the key of its kept window), its title and its series. */
export type PlotConfig = {
  id: string;
  title?: string;
  series: PlotSeries[];
  scales?: Record<string, { range?: [number, number] }>;
};

/** The Flight card (design 8.3): four series with fixed names, in the units that the tap sends
 *  (SI; rad, open point 3 of the design). The labels are those of the mockup of 8.3. */
export const FLIGHT: PlotConfig = {
  id: "flight",
  title: "Flight",
  series: [
    { key: "/fcs/plant/truth:position_ned_m[2]", label: "down", unit: "m" },
    {
      key: "/fcs/plant/truth:velocity_body_ms[0]",
      label: "forward",
      unit: "m/s",
    },
    { key: "/fcs/plant/truth:roll_rad", label: "roll", unit: "rad" },
    { key: "/fcs/plant/truth:pitch_rad", label: "pitch", unit: "rad" },
  ],
};

/** The token of the colour of a line of a chart. */
export const PLOT_LINE = "--accent";

/** Its title; else its series' labels, each once, joined ("Height · Range · Speed"); else "Plot n". */
export function plotTitle(plot: PlotConfig, index: number): string {
  const title = plot.title?.trim();
  if (title) return title;
  const labels = [
    ...new Set(plot.series.map((s) => s.label.trim()).filter(Boolean)),
  ];
  return labels.length ? labels.join(" · ") : `Plot ${index + 1}`;
}

export interface PlotGroup {
  id: string;
  series: {
    key: string;
    label: string;
    unit: string;
    color: string;
    scale: string;
  }[];
  bands: { series: [number, number]; token: string }[];
  scales: Record<string, { auto: boolean; range?: [number, number] }>;
  axes: { scale: string; label: string }[];
}

/** A plot's chart: its series, a y scale and axis per unit (auto unless a range is set), a band
 *  between a series and its `bandWith`. */
export function plotGroup(plot: PlotConfig): PlotGroup {
  const units = [...new Set(plot.series.map((s) => s.unit))];
  const series = plot.series.map((s) => ({
    key: s.key,
    label: s.label,
    unit: s.unit,
    color: PLOT_LINE,
    scale: s.unit,
  }));
  const bands: PlotGroup["bands"] = [];
  plot.series.forEach((s, i) => {
    if (!s.bandWith) return;
    const j = plot.series.findIndex((t) => t.key === s.bandWith);
    // uPlot series indices are 1-based (0 is time)
    if (j !== -1) bands.push({ series: [i + 1, j + 1], token: PLOT_LINE });
  });
  const scales: PlotGroup["scales"] = {};
  for (const unit of units) {
    const range = plot.scales?.[unit]?.range;
    scales[unit] = Array.isArray(range)
      ? { auto: false, range }
      : { auto: true };
  }
  return {
    id: plot.id,
    series,
    bands,
    scales,
    axes: units.map((unit) => ({ scale: unit, label: unit })),
  };
}

const NO_TIMES = new Float64Array(0);
const NO_VALUES = new Float32Array(0);

/** The data of a chart of one series: the time column, then the values. These are the views
 *  of the ring (no copy): read them again for each draw, a view is good until the next batch.
 *  No ring (no sample of the epoch yet): empty columns. */
export function chartData(
  ring: Pick<Ring, "times" | "values"> | undefined,
): uPlot.AlignedData {
  return ring === undefined ? [NO_TIMES, NO_VALUES] : [ring.times, ring.values];
}

/** The data of one series of a card. */
export type SeriesData = {
  key: string;
  data: uPlot.AlignedData;
  length: number;
  /** The sim time of the newest sample, s, or null. */
  newest: number | null;
  /** The newest value, or null. */
  latest: number | null;
};

/** The data of a card: its series from the rings of `live`, and the mark "reset at epoch N"
 *  at its left end (design 8.2), or null. */
export function cardData(
  group: PlotGroup,
  live: Pick<LiveState, "rings" | "resetMark">,
): { series: SeriesData[]; mark: string | null } {
  return {
    series: group.series.map(({ key }) => {
      const ring = live.rings.get(key);
      const data = chartData(ring);
      const length = data[0].length;
      return {
        key,
        data,
        length,
        newest: length === 0 ? null : (data[0][length - 1] as number),
        latest: length === 0 ? null : (data[1][length - 1] as number),
      };
    }),
    mark: live.resetMark,
  };
}

/** The colours and the font of a chart. */
export type ChartColours = {
  line: string;
  axis: string;
  grid: string;
  font: string;
};

/** The size of the axis text of a chart, CSS pixels (no source: smaller than the 13 px text of
 *  the cards, as the labels of the view tools). */
const AXIS_TEXT_PX = 11;

/** The colours of a chart from the tokens of the page (`read` gives the value of a CSS
 *  variable): the line in the accent, the axis text in the muted text, the grid lines as faint
 *  as the major lines of the grid of the view. */
export function chartColours(read: (token: string) => string): ChartColours {
  const value = (token: string) => read(token).trim();
  return {
    line: value(PLOT_LINE),
    axis: value("--panel-muted"),
    grid: withAlpha(value("--grid-line"), Number(value("--grid-major-alpha"))),
    font: `${AXIS_TEXT_PX}px ${value("--font")}`,
  };
}

/** The colour `#rrggbb` with the alpha `alpha`; another form of colour as it is. */
function withAlpha(colour: string, alpha: number): string {
  const found = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(colour);
  if (found === null || !Number.isFinite(alpha)) return colour;
  const [r, g, b] = found.slice(1).map((hex) => parseInt(hex, 16));
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
