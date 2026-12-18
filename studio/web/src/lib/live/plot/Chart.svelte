<!-- copied from fcs-webgui controller-view d4365cf, src/lib/components/Chart.svelte -->
<script lang="ts">
  // One chart of a plot card of the live desk (design 8.3): one series of a channel against the
  // sim time, drawn by uPlot on a canvas. Changed from fcs-webgui: `$props()` in place of
  // `export let`; the data is the ring of the channel in `LiveState` (live/state.svelte.ts):
  // the float64 times and the float32 values go to uPlot as typed arrays, with no copy; the
  // title row shows the label, the unit and the value (the newest, or the value at the
  // cursor) in place of the legend of uPlot; the colours and the font come from the tokens of
  // the page (plot_group.ts `chartColours`), read at the mount (the page has one look).
  //
  // The draw: at most one `setData` for each animation frame, only when the ring changed (its
  // `version`), the x range changed or the chart became active. A hidden or small card does not
  // draw and catches up when it shows. The x range comes from the card (plot_view.svelte.ts):
  // while live it ends at the newest sample; while the plant is paused or stale no sample comes
  // and the chart holds.
  import { onDestroy, onMount, untrack } from "svelte";
  import uPlot from "uplot";
  import "uplot/dist/uPlot.min.css";
  import type { Ring } from "#lib/live/state.svelte.ts";
  import { axisWidth, latestIndex, tickLabels } from "./chart_format.ts";
  import { chartColours, chartData } from "./plot_group.ts";
  import { wheelZoomPlugin } from "./uplot_zoom.ts";

  type Props = {
    /** The samples of the channel; undefined: no sample of this epoch yet. */
    ring: Ring | undefined;
    label: string;
    unit: string;
    /** The charts with the same key show the cursor at the same time. */
    syncKey: string;
    /** The x range, s of sim time. */
    xRange: [number, number];
    /** False: the chart does not draw (a hidden or small card). */
    active: boolean;
    /** True while the card follows the newest sample. */
    live: boolean;
    onZoom?: (range: [number, number]) => void;
    onInteract?: () => void;
    onLiveZoom?: (factor: number) => void;
    onResume?: () => void;
  };
  let {
    ring,
    label,
    unit,
    syncKey,
    xRange,
    active,
    live,
    onZoom,
    onInteract,
    onLiveZoom,
    onResume,
  }: Props = $props();

  /** The height of the plot, CSS pixels (no source: four charts and their axes in a card of
   *  about 200 px). */
  const PLOT_HEIGHT = 112;
  /** The width of the line, CSS pixels (no source: a thin line). */
  const LINE_WIDTH = 1.25;
  /** The decimals of the value in the title row (no source: the mockup of design 8.3 shows
   *  "-0.152"). */
  const DECIMALS = 3;
  /** The tick of an axis and the gap to its text, CSS pixels (no source). */
  const TICK = 4;
  const GAP = 3;
  /** The least width of the y axis, CSS pixels (no source). */
  const Y_AXIS_LEAST = 32;

  let chartDiv: HTMLDivElement;
  let u: uPlot | null = null;
  let resize: ResizeObserver | null = null;
  let frame: number | null = null;
  /** True while the chart sets its own x range: a `setScale` then is no zoom of the person. */
  let syncing = false;
  /** The value of the title row: at the cursor, else the newest. */
  let value = $state<number | null>(null);

  /** The value of the title row: at the cursor when it is on the plot, else the newest. */
  function showValue(chart: uPlot): void {
    const at = chart.cursor.idx;
    const idx =
      at === null || at === undefined || (chart.cursor.left ?? -1) < 0
        ? latestIndex(chart.data)
        : at;
    const values = chart.data[1];
    value = idx >= 0 && values !== undefined ? (values[idx] ?? null) : null;
  }

  function options(): uPlot.Options {
    const colours = chartColours((name) =>
      getComputedStyle(document.documentElement).getPropertyValue(name),
    );
    const axis = {
      stroke: colours.axis,
      font: colours.font,
      grid: { stroke: colours.grid, width: 1 },
      ticks: { stroke: colours.grid, width: 1, size: TICK },
      gap: GAP,
    };
    // the width of a text in the font of the axes (a canvas of its own: uPlot sets the font of
    // its canvas for each axis as it draws it)
    const context = document.createElement("canvas").getContext("2d");
    if (context !== null) context.font = colours.font;
    const measure = (text: string) =>
      // with no 2-D context: 6 px for each character (no source)
      context === null ? text.length * 6 : context.measureText(text).width;
    return {
      width: chartDiv.clientWidth,
      height: PLOT_HEIGHT,
      legend: { show: false },
      cursor: {
        sync: { key: syncKey },
        drag: { x: true, y: false },
      },
      scales: { x: { time: false, auto: false }, [unit]: { auto: true } },
      plugins: [
        wheelZoomPlugin({
          factor: 0.8,
          live: () => live,
          onLiveZoom: (f) => onLiveZoom?.(f),
          onResume: () => onResume?.(),
        }),
      ],
      hooks: {
        setCursor: [(chart) => showValue(chart)],
        setScale: [
          (chart, key) => {
            const { min, max } = chart.scales.x;
            if (key === "x" && !syncing && min != null && max != null)
              onZoom?.([min, max]);
          },
        ],
        ready: [
          (chart) => {
            showValue(chart);
            // a pan (the middle drag of the zoom plugin) leaves live; a box zoom does through
            // onZoom
            chart.over.addEventListener("uplot-interact", () => onInteract?.());
          },
        ],
      },
      axes: [
        {
          ...axis,
          size: 24, // the height of the x axis, px (no source)
          values: (_u, splits, _axis, _space, incr) =>
            tickLabels(splits, incr, "s"),
        },
        {
          ...axis,
          scale: unit,
          // the room beside the labels: the tick, the gap and 8 px more (no source)
          size: (_u, values) =>
            axisWidth(values, measure, TICK + GAP + 8, Y_AXIS_LEAST),
          values: (_u, splits, _axis, _space, incr) =>
            tickLabels(splits, incr, ""),
        },
      ],
      series: [
        { label: "sim time" },
        {
          label,
          scale: unit,
          stroke: colours.line,
          width: LINE_WIDTH,
          points: { show: false },
        },
      ],
    };
  }

  /** Draw the newest data of the ring in the x range of now. */
  function draw(): void {
    frame = null;
    const chart = u;
    if (chart === null || !active) return;
    const [min, max] = xRange;
    syncing = true;
    chart.batch(() => {
      chart.setData(chartData(ring));
      if (max > min) chart.setScale("x", { min, max });
    });
    syncing = false;
    showValue(chart);
  }

  onMount(() => {
    u = new uPlot(options(), chartData(ring), chartDiv);
    resize = new ResizeObserver(() => {
      if (u !== null && chartDiv.clientWidth > 0)
        u.setSize({ width: chartDiv.clientWidth, height: PLOT_HEIGHT });
    });
    resize.observe(chartDiv);
    draw();
  });

  onDestroy(() => {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    resize?.disconnect();
    u?.destroy();
    u = null;
  });

  // A new batch of the ring, a new ring (a new epoch), a new x range, or the chart becomes
  // active: one draw at the next animation frame.
  $effect(() => {
    void ring?.version;
    void xRange;
    if (!active) return;
    untrack(() => {
      if (frame === null && u !== null) frame = requestAnimationFrame(draw);
    });
  });
</script>

<figure class="chart" data-chart={label}>
  <figcaption class="chart-title">
    <span class="chart-label">{label}</span>
    <span class="chart-unit">{unit}</span>
    <span class="chart-value">
      {value === null || !Number.isFinite(value) ? "" : value.toFixed(DECIMALS)}
    </span>
  </figcaption>
  <div class="chart-plot" bind:this={chartDiv}></div>
</figure>

<style>
  .chart {
    display: flex;
    flex-direction: column;
    min-width: 0;
    margin: 0;
  }
  .chart-title {
    display: flex;
    align-items: baseline;
    gap: 6px;
    min-width: 0;
    padding: 0 2px;
    white-space: nowrap;
  }
  .chart-unit {
    color: var(--panel-muted);
  }
  .chart-value {
    margin-left: auto;
    font-family: var(--font-numbers);
    font-variant-numeric: tabular-nums;
  }
  .chart-plot {
    min-width: 0;
  }
  /* the box zoom of uPlot in the accent of the page */
  .chart-plot :global(.u-select) {
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }
</style>
