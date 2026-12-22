<script lang="ts">
    import { onMount, onDestroy } from 'svelte';
    import uPlot from 'uplot';
    import 'uplot/dist/uPlot.min.css';
    import { wheelZoomPlugin } from '$lib/plugins/uplot-zoom';
    import { drawableRange, latestIndex, tickLabels, validRange } from './chartFormat';

    export let data: [number[], ...(number | null)[][]];
    export let series: any[];
    export let syncKey: string;
    export let xRange: [number, number] | null;
    // Bands: array of { series: [idx1, idx2], fill: color } for color fill between two series
    export let bands: { series: [number, number]; fill: string }[] = [];
    // Scales config: { [scaleName]: { auto: boolean, range?: [min, max] } }
    export let scales: Record<string, { auto: boolean; range?: [number, number] }> = {};
    // Axes config: array of axis configs (first is always X axis)
    export let axes: { scale: string; label: string }[] = [];
    // Fill the container's height (a dock pane) instead of 250 px; draw only while active (a hidden
    // pane skips drawing and catches up when shown).
    export let fill = false;
    export let active = true;
    export let onZoom: ((range: [number, number]) => void) | undefined = undefined;
    export let onInteract: (() => void) | undefined = undefined;
    // Live: a wheel zoom changes the live window (onLiveZoom) instead of the chart's range; a double-click
    // returns to live (onResume). A plain click no longer leaves live: only a box zoom or a pan do.
    export let live = false;
    export let onLiveZoom: ((factor: number) => void) | undefined = undefined;
    export let onResume: (() => void) | undefined = undefined;

    const legendHeight = (): number => (u?.root.querySelector('.u-legend') as HTMLElement | null)?.offsetHeight ?? 0;
    // (40 px at least: a short pane keeps its legend in view.)
    const heightFor = (h: number): number => (fill ? Math.max(40, h - legendHeight()) : 250);

    /** The cursor off the plot: the legend shows each series' latest value, not "--". */
    function showLatest(chart: uPlot): void {
        const off = chart.cursor.left == null || chart.cursor.left < 0;
        const idx = latestIndex(chart.data as unknown as unknown[][]);
        if (off && idx >= 0) chart.setLegend({ idx }, false);
    }

    let chartDiv: HTMLDivElement;
    let u: uPlot | null = null;
    let isSyncing = true; // Guard initialization
    let ro: ResizeObserver | null = null;
    let observedLegend: Element | null = null;
    /** The plot fitted to its container: the container's height less its legend's when filling, else
     *  250 px — re-fitted when either changes size (a legend settles after creation, re-wraps with the
     *  width; measured at once it read 120–210 px for a 17 px legend). */
    function fit(): void {
        if (u && chartDiv) u.setSize({ width: chartDiv.clientWidth, height: heightFor(chartDiv.clientHeight) });
    }
    function observe(): void {
        ro ??= new ResizeObserver(fit);
        ro.observe(chartDiv);
        if (!fill || !u) return;
        if (observedLegend) ro.unobserve(observedLegend);
        observedLegend = u.root.querySelector('.u-legend');
        if (observedLegend) ro.observe(observedLegend);
    }

    // Track series, bands, scales, and axes config to detect changes
    let lastSeriesJson = '';
    let lastBandsJson = '';
    let lastScalesJson = '';
    let lastAxesJson = '';

    /** The automatic y range: that of uPlot (its padding 0.1), never of almost zero width. */
    const autoRange = (_u: uPlot, min: number | null, max: number | null): uPlot.Range.MinMax =>
        min == null || max == null ? [null, null] : drawableRange(uPlot.rangeNum(min, max, 0.1, true) as [number, number]);

    function buildOptions(): uPlot.Options {
        // Build bands config for uPlot (need both directions for proper fill)
        const uplotBands: uPlot.Band[] = bands.flatMap(b => [
            { series: b.series, fill: b.fill },
            { series: [b.series[1], b.series[0]] as [number, number], fill: b.fill }
        ]);

        // Build scales config for uPlot
        const uplotScales: uPlot.Scales = { x: { time: false, auto: false } };
        for (const [name, cfg] of Object.entries(scales)) {
            uplotScales[name] = {
                auto: cfg.auto,
                range: cfg.range && !cfg.auto ? cfg.range : autoRange
            };
        }

        // Build axes config for uPlot
        const uplotAxes: uPlot.Axis[] = [
            { stroke: "#64748b", grid: { stroke: "#e2e8f0" } } // X axis
        ];
        axes.forEach((axis, index) => {
            uplotAxes.push({
                scale: axis.scale,
                stroke: "#64748b",
                grid: { stroke: index === 0 ? "#e2e8f0" : "transparent" }, // Only first Y axis shows grid
                size: 60,
                side: index === 0 ? 3 : 1, // First Y axis on left (3), others on right (1)
                values: (u: uPlot, vals: number[], _axis: number, _space: number, incr: number) => tickLabels(vals, incr, axis.label)
            });
        });

        // If no custom axes provided, use default single Y axis
        if (axes.length === 0) {
            uplotAxes.push({ stroke: "#64748b", grid: { stroke: "#e2e8f0" } });
        }

        return {
            width: chartDiv?.clientWidth || 0,
            height: heightFor(chartDiv?.clientHeight ?? 250),
            cursor: {
                sync: { key: syncKey },
                drag: { x: true, y: false }
            },
            scales: uplotScales,
            plugins: [
                wheelZoomPlugin({ factor: 0.8, live: () => live, onLiveZoom: (f) => onLiveZoom?.(f), onResume: () => onResume?.() })
            ],
            hooks: {
                setCursor: [(chart) => showLatest(chart)],
                setScale: [
                    (chart) => {
                        if (!isSyncing && chart.scales.x.min != null) {
                            onZoom?.([chart.scales.x.min, chart.scales.x.max!]);
                        }
                    }
                ],
                ready: [
                    (chart) => {
                        showLatest(chart);
                        const el = chart.root.querySelector('.u-over');
                        // A pan (the zoom plugin's middle-drag) leaves live; a box zoom does through onZoom.
                        if (el) el.addEventListener('uplot-interact', () => onInteract?.());
                    }
                ]
            },
            axes: uplotAxes,
            series: [{ label: "Time" }, ...series],
            bands: uplotBands.length > 0 ? uplotBands : undefined
        };
    }

    function createChart() {
        if (!chartDiv) return;

        // Destroy existing chart
        if (u) {
            u.destroy();
            u = null;
        }

        const opts = buildOptions();
        u = new uPlot(opts, data, chartDiv);
        observe();

        isSyncing = true;
        // Only a range of nonzero width: uPlot loops with no end on a zero width (see plotView.follow).
        const range = xRange;
        if (validRange(range)) quietly(u, (chart) => chart.setScale('x', { min: range[0], max: range[1] }));

        setTimeout(() => isSyncing = false, 100);
        lastSeriesJson = JSON.stringify(series);
        lastBandsJson = JSON.stringify(bands);
        lastScalesJson = JSON.stringify(scales);
        lastAxesJson = JSON.stringify(axes);
    }

    onMount(() => {
        createChart();
    });

    onDestroy(() => { if (u) u.destroy(); ro?.disconnect(); });

    // Recreate chart when series, bands, scales, or axes config changes
    $: {
        const newSeriesJson = JSON.stringify(series);
        const newBandsJson = JSON.stringify(bands);
        const newScalesJson = JSON.stringify(scales);
        const newAxesJson = JSON.stringify(axes);
        if (chartDiv && (newSeriesJson !== lastSeriesJson || newBandsJson !== lastBandsJson || newScalesJson !== lastScalesJson || newAxesJson !== lastAxesJson)) {
            createChart();
        }
    }

    /** Run `change` (a data or range update of this component, not of the person) with the guard on,
     *  as one uPlot batch: uPlot commits and fires its hooks before the batch returns, so the setScale
     *  hook sees the guard. Without the batch uPlot commits in a later microtask, after the guard is
     *  off, and the hook took each update for a zoom: plotView.zoom, a new range, a new update, and so
     *  on in one task with no end (fcs-webgui bd78d3b; it showed when the plots got rows, Task 12). */
    function quietly(chart: uPlot, change: (chart: uPlot) => void): void {
        const before = isSyncing;
        isSyncing = true;
        try { chart.batch(change); } finally { isSyncing = before; }
    }

    // Update data and range without recreating
    $: if (u && data && active) {
        quietly(u, (chart) => {
            chart.setData(data);
            if (validRange(xRange)) chart.setScale('x', { min: xRange[0], max: xRange[1] });
        });
        showLatest(u);
    }
</script>

<div class="bg-white shadow-sm overflow-hidden {fill ? 'chart-fill h-full' : ''}" bind:this={chartDiv}></div>

<style>
    /* In a dock pane (fill): a compact legend — smaller, tighter, without the Time entry — so a short
       pane keeps most of its height for the plot. */
    .chart-fill :global(.u-legend) { font-size: 11px; line-height: 1.2; }
    .chart-fill :global(.u-legend th) { font-weight: 500; }
    .chart-fill :global(.u-legend .u-series > *) { padding: 1px 3px; }
    .chart-fill :global(.u-legend .u-series:first-child) { display: none; }
</style>