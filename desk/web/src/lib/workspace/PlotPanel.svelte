<!--
  PlotPanel — one plot of the graph setup in its dock pane: its chart filling the pane (the x range
  shared through plotView), ⚙ opening the setup's editor at this plot; drawing skipped while the pane
  is not visible, caught up when shown. In history mode a pill says so (and how far behind the newest
  sample) and returns to live.
-->
<script lang="ts">
    import Chart from '$lib/components/Chart.svelte';
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import { drawers } from '$lib/stores/drawers';
    import { behindSeconds, plotView } from './plotView';
    import { chartData, plotGroup } from './plotGroup';
    import type { PlotConfig } from '$lib/types';
    import { Pause, Settings } from '@lucide/svelte';

    let { plot, visible }: { plot: PlotConfig; visible: boolean } = $props();
    const group = $derived(plotGroup(plot, $graphConfig.availableFields));
    const behind = $derived($plotView.live ? 0 : behindSeconds($plotView.range, ($telemetry.data.get('time') ?? []) as number[]));
</script>

<div class="relative h-full w-full bg-white">
    <button type="button" class="absolute top-1 right-1 z-10 flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white/90 text-slate-600 hover:text-slate-900"
        aria-label="Configure this plot" title="Configure this plot" onclick={() => drawers.open('graphs', plot.id)}>
        <Settings class="h-4 w-4" />
    </button>
    {#if !$plotView.live}
        <button type="button" aria-label="Back to live" title="Back to live (End, or double-click a plot)" onclick={plotView.resume}
            class="absolute top-1 left-1/2 z-10 flex h-7 -translate-x-1/2 items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50/95 px-3 text-xs font-medium text-amber-800 shadow-sm hover:bg-amber-100">
            <Pause class="h-3 w-3" /> Paused{behind >= 0.5 ? ` · ${behind.toFixed(0)} s behind` : ''}
            <span class="text-amber-600">·</span> <span class="underline">Back to live</span>
        </button>
    {/if}
    <Chart fill active={visible}
        data={chartData(group.series.map((s) => s.key), $telemetry.data)}
        series={group.series.map((s) => ({ label: s.label, stroke: s.color, width: 1.5, scale: s.scale }))}
        bands={group.bands} scales={group.scales} axes={group.axes} syncKey="boat_sync"
        xRange={$plotView.range} onZoom={plotView.zoom} onInteract={plotView.interact}
        live={$plotView.live} onLiveZoom={plotView.zoomLive} onResume={plotView.resume} />
</div>
