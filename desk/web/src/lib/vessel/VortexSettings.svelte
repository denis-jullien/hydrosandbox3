<!--
  VortexSettings — the vortex layer's settings in the Graphics drawer: Γ raw per horseshoe (else the net
  strength, coincident segments summed), and a fixed colour range (m²/s; started at the current automatic
  range) instead of the automatic one.
-->
<script lang="ts">
    import { get } from 'svelte/store';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { vortexLegend } from './vortices';

    const chip = (on: boolean) =>
        `h-7 rounded border px-2 text-xs ${on ? 'border-sky-600 bg-sky-100 text-sky-900' : 'border-slate-300 text-slate-700 hover:bg-slate-100 hover:text-slate-950'}`;
    /** A range rounded to 2 significant digits. */
    const round = (v: number) => parseFloat(v.toPrecision(2));

    function toggleFixed(): void {
        if (get(viewerOptions).vortexFixedRange !== null) return viewerOptions.setVortexFixedRange(null);
        const current = get(vortexLegend)?.range;
        viewerOptions.setVortexFixedRange(current && current > 0 ? round(current) : 1);
    }
    function typed(e: Event): void {
        const input = e.currentTarget as HTMLInputElement;
        const v = Number(input.value.replace(',', '.'));
        if (v > 0 && Number.isFinite(v)) viewerOptions.setVortexFixedRange(v);
        else input.value = String($viewerOptions.vortexFixedRange ?? '');
    }
</script>

<span class="block pt-1">vortex wake (B)</span>
<div class="flex flex-wrap items-center gap-1">
    <button type="button" class={chip($viewerOptions.vortexRaw)} onclick={viewerOptions.toggleVortexRaw}
        title="each horseshoe's own Γ, instead of coincident segments summed (the net strength)">raw per horseshoe</button>
    <button type="button" class={chip($viewerOptions.vortexFixedRange !== null)} onclick={toggleFixed}
        title="a fixed colour range for Γ, instead of following each frame's largest |Γ|">fixed range</button>
    {#if $viewerOptions.vortexFixedRange !== null}
        <span class="flex items-center gap-1">±<input class="h-7 w-16 rounded border border-slate-300 px-1 text-right font-mono text-xs" inputmode="decimal"
            value={$viewerOptions.vortexFixedRange} onchange={typed} aria-label="fixed Γ range" /> m²/s</span>
    {/if}
</div>
