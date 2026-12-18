<script lang="ts">
    import { onMount, onDestroy } from 'svelte';
    import uPlot from 'uplot';
    import 'uplot/dist/uPlot.min.css';

    export let data: [number[], ...(number | null)[][]];
    export let viewRange: [number, number] | null;
    export let onChange: ((range: [number, number]) => void) | undefined = undefined;
    // Draw only while active (a hidden pane skips drawing and catches up when shown).
    export let active = true;

    let chartDiv: HTMLDivElement;
    let u: uPlot;
    let isUpdating = false;

    $: options = {
        width: 0, height: 40,
        cursor: {
            points: { show: false },
            // Enable standard selection dragging
            drag: { setScale: false, setSelect: true, x: true, y: false }
        },
        legend: { show: false },
        scales: { x: { time: false, auto: true }, y: { auto: true } },
        axes: [ { show: false }, { show: false } ],
        series: [ {}, { stroke: "#94a3b8", fill: "rgba(148, 163, 184, 0.2)", width: 1 } ],
        hooks: {
            setSelect: [
                (u) => {
                    if (isUpdating) return;
                    const min = u.posToVal(u.select.left, 'x');
                    const max = u.posToVal(u.select.left + u.select.width, 'x');
                    onChange?.([min, max]);
                }
            ]
        }
    } as uPlot.Options;

    let ro: ResizeObserver;
    onMount(() => {
        options.width = chartDiv.clientWidth;
        u = new uPlot(options, data, chartDiv);
        ro = new ResizeObserver(entries => {
            if (u) u.setSize({ width: entries[0].contentRect.width, height: 40 });
        });
        ro.observe(chartDiv);
    });
    onDestroy(() => { if (u) u.destroy(); if (ro) ro.disconnect(); });

    $: if (u && data && active) u.setData(data);

    // Sync from Parent
    $: if (u && viewRange) {
        const [min, max] = viewRange;
        if (u.scales.x.min != null && u.scales.x.max != null) {
            const left = u.valToPos(min, 'x');
            const right = u.valToPos(max, 'x');
            const width = Math.max(right - left, 1);
            
            isUpdating = true;
            u.setSelect({ left, width, height: u.bbox.height / window.devicePixelRatio }, false);
            isUpdating = false;
        }
    }
</script>

<div class="relative w-full h-[40px]">
    <div class="rounded-md border border-slate-300 bg-slate-50 overflow-hidden" bind:this={chartDiv}></div>
    <style>
        /* Standard uPlot Selection styling */
        :global(.u-select) {
            background: rgba(59, 130, 246, 0.2) !important; /* Blue Tint */
            border: 1px solid rgba(59, 130, 246, 0.6);
            pointer-events: auto; /* Allow Dragging */
        }
    </style>
</div>