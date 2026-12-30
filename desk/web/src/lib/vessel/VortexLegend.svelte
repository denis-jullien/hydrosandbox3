<!--
  VortexLegend — the vortex layer's colour key while the layer is on: the Γ map (blue → grey → red)
  over ±range, its unit, and whether the range follows the frames (auto) or is fixed (Graphics drawer).
-->
<script lang="ts">
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { NO_FLOW_TEXT, vortexLegend } from './vortices';

    const fmt = (v: number) => (v >= 10 ? v.toFixed(0) : v >= 1 ? v.toFixed(1) : v.toPrecision(2));
</script>

{#if $viewerOptions.showVortices}
    <div class="rounded-md border border-slate-700 bg-slate-900/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-200 backdrop-blur-sm">
        {#if $vortexLegend === 'none'}
            <span class="text-slate-400">{NO_FLOW_TEXT}</span>
        {:else if $vortexLegend}
            <div class="mb-1 flex items-center justify-between gap-3 text-[10px] uppercase tracking-wider text-slate-400">
                <span>Γ vortices</span><span>{$vortexLegend.fixed ? 'fixed' : 'auto'}</span>
            </div>
            <div class="h-2 w-44 rounded-sm" style="background: linear-gradient(to right, rgb(70,145,255), rgb(150,150,150), rgb(245,80,60))"></div>
            <div class="mt-0.5 flex justify-between tabular-nums">
                <span>−{fmt($vortexLegend.range)}</span><span class="text-slate-400">m²/s</span><span>+{fmt($vortexLegend.range)}</span>
            </div>
        {:else}
            <span class="text-slate-400">Waiting for /fcs/view/flow…</span>
        {/if}
    </div>
{/if}
