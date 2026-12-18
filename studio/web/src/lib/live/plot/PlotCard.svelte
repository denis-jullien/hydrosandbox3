<!-- copied from fcs-webgui controller-view d4365cf, src/lib/workspace/PlotPanel.svelte and src/lib/workspace/PlotLiveControls.svelte -->
<script lang="ts">
  // A plot card of the live desk (design 8.3): a floating card of the studio (blocks/Card.svelte)
  // in place of a dock pane of fcs-webgui. Slice 1 has one card, Flight: one chart for each of
  // its four channels (plot_group.ts `FLIGHT`), side by side, with one x range of sim time for
  // the card (plot_view.svelte.ts). The windows 10, 30 and 60 s (the browser keeps the choice);
  // a wheel-zoomed window shows as its own chip. A box zoom or a pan leaves live: a pill says
  // how far the range is behind the newest sample and goes back to live. The mark "reset at
  // epoch N" is at the left end of the card (design 8.2). A quiet line says when the plot data
  // has holes: the batches that the server did not send to this page (`live.dropped`, design
  // 12.5) and the records that the tap lost (`Ring.lost`); no design text. The charts draw only
  // while the card shows and is not small.
  //
  // Left out of fcs-webgui: the button that opens the plot editor (slice 2), the state chip
  // ("Live" / "Paused · Resume": its words are those of the commands of the plant in the time
  // strip), the key End (the tree has its own End), and the state of the bridge (the foot line
  // says the state of the link).
  import Card from "#lib/blocks/Card.svelte";
  import { untrack } from "svelte";
  import type { LiveState } from "#lib/live/state.svelte.ts";
  import Chart from "./Chart.svelte";
  import {
    FLIGHT,
    plotGroup,
    plotTitle,
    type PlotConfig,
  } from "./plot_group.ts";
  import {
    PLOT_WINDOW_KEY,
    PlotView,
    WINDOWS,
    behindSeconds,
  } from "./plot_view.svelte.ts";

  type Props = {
    live: LiveState;
    /** False while the cards are hidden (F9): the charts do not draw. */
    visible: boolean;
    onclose: () => void;
    /** The card (slice 1: Flight). */
    plot?: PlotConfig;
  };
  let { live, visible, onclose, plot = FLIGHT }: Props = $props();

  const group = $derived(plotGroup(plot));
  const title = $derived(plotTitle(plot, 0));
  // svelte-ignore state_referenced_locally
  const view = new PlotView(`${PLOT_WINDOW_KEY}.${plot.id}`);
  let small = $state(false);
  const active = $derived(visible && !small);

  /** The ring of each series (a new epoch gives new rings). */
  const rings = $derived(group.series.map((s) => live.rings.get(s.key)));
  /** The ring with the newest sample, or undefined. */
  function newestRing() {
    let found: (typeof rings)[number] = undefined;
    for (const ring of rings) {
      if (ring === undefined || ring.length === 0) continue;
      if (
        found === undefined ||
        ring.times[ring.length - 1] > found.times[found.length - 1]
      )
        found = ring;
    }
    return found;
  }

  // Live: the range ends at the newest sample of the card at each batch, and at a new window.
  $effect(() => {
    for (const ring of rings) void ring?.version;
    void view.live;
    void view.window;
    untrack(() => {
      const ring = newestRing();
      if (ring !== undefined) view.follow(ring.times);
    });
  });

  // A clear of the rings (a reset, a new plant, a channel whose time went back): the plot data
  // went (design 8.2), so a range of history in it has no meaning: the card follows again. The
  // count of the clears rises also when two new plants in a row have the same epoch.
  $effect(() => {
    void live.cleared;
    untrack(() => view.resume());
  });

  /** The records that the tap lost on the channels of the card (the most of its rings: the
   *  channels of one topic have the same count), or 0. */
  const lost = $derived.by(() => {
    for (const ring of rings) void ring?.version; // `lost` changes with each batch
    return Math.max(0, ...rings.map((ring) => ring?.lost ?? 0));
  });
  /** The quiet line of the holes in the plot data, or null. */
  const holes = $derived(
    [
      live.dropped > 0
        ? `${live.dropped} ${live.dropped === 1 ? "batch" : "batches"} not shown`
        : null,
      lost > 0 ? `${lost} ${lost === 1 ? "record" : "records"} lost` : null,
    ]
      .filter((part) => part !== null)
      .join(" · ") || null,
  );

  /** How far the range ends before the newest sample, s; 0 while live. */
  const behind = $derived.by(() => {
    for (const ring of rings) void ring?.version;
    if (view.live) return 0;
    const ring = newestRing();
    return ring === undefined ? 0 : behindSeconds(view.range, ring.times);
  });

  const custom = $derived(
    !(WINDOWS as readonly number[]).includes(view.window),
  );
  const windowLabel = (s: number) =>
    s < 10 ? s.toFixed(1).replace(/\.0$/, "") : s.toFixed(0);
</script>

<Card {title} bind:small {onclose}>
  <div class="plot-top">
    {#if live.resetMark !== null}
      <span class="reset-mark" data-reset-mark>{live.resetMark}</span>
    {/if}
    {#if holes !== null}
      <span class="holes" data-plot-holes>{holes}</span>
    {/if}
    {#if !view.live}
      <button
        type="button"
        class="back"
        aria-label="Back to live"
        title="Back to live (or a double click on a chart)"
        onclick={() => view.resume()}
      >
        History{behind >= 0.5 ? ` · ${behind.toFixed(0)} s behind` : ""} ·
        <span class="back-word">Back to live</span>
      </button>
    {/if}
    <span class="windows" role="group" aria-label="Window of the plots">
      {#each WINDOWS as s (s)}
        <button
          type="button"
          class="window"
          data-window={s}
          aria-pressed={view.window === s}
          onclick={() => view.setWindow(s)}
        >
          {s} s
        </button>
      {/each}
      {#if custom}
        <span
          class="window"
          aria-current="true"
          title="The window of a zoom with the wheel"
        >
          {windowLabel(view.window)} s
        </span>
      {/if}
    </span>
  </div>
  <div class="charts">
    {#each group.series as series, k (series.key)}
      <Chart
        ring={rings[k]}
        label={series.label}
        unit={series.unit}
        syncKey={`plot-${plot.id}`}
        xRange={view.range}
        {active}
        live={view.live}
        onZoom={(range) => view.zoom(range)}
        onInteract={() => view.interact()}
        onLiveZoom={(factor) => view.zoomLive(factor)}
        onResume={() => view.resume()}
      />
    {/each}
  </div>
</Card>

<style>
  .plot-top {
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: var(--control-height);
    margin-bottom: 4px;
  }
  .reset-mark,
  .holes {
    color: var(--panel-muted);
    white-space: nowrap;
  }
  .back {
    height: var(--control-height);
    padding: 0 8px;
    border: 1px solid var(--band-border);
    border-radius: var(--control-radius);
    background: var(--band-background);
    color: var(--band-text);
    white-space: nowrap;
    cursor: pointer;
  }
  .back-word {
    text-decoration: underline;
  }
  .windows {
    display: inline-flex;
    gap: 2px;
    margin-left: auto;
  }
  .window {
    height: var(--control-height);
    padding: 0 6px;
    border-radius: var(--control-radius);
    color: var(--panel-muted);
    line-height: var(--control-height);
    white-space: nowrap;
  }
  button.window {
    cursor: pointer;
  }
  button.window:hover {
    background: var(--hover-background);
    color: var(--panel-text);
  }
  .window[aria-pressed="true"],
  .window[aria-current="true"] {
    background: var(--chosen-background);
    color: var(--accent);
    box-shadow: inset 0 -2px 0 var(--accent);
  }
  .window:focus-visible,
  .back:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .charts {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
  }
</style>
