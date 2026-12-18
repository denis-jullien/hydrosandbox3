<!--
  Plant tab — browser for contributor aux_outputs. Lets the user pick
  one of the declared per_panel / per_flap / per_articulation /
  per_actuator outputs (γ, V_vent, Wagner y1/y2, Sears yS1/yS2,
  hinge_lag, servo torques, …) and view the per-entry values.

  Channels are auto-registered server-side: only outputs the active
  contributors declare via `ContributorOutput.aux_outputs` show up.
  Empty selectors mean no aux_outputs at all.
-->
<script lang="ts">
    import { onMount } from 'svelte';
    import {
        auxOutputsTracker,
        type AuxOutputSample,
    } from '$lib/sim/stores/auxOutputsTracker';

    const samples = $derived($auxOutputsTracker.samples);
    const availableKeys = $derived(Array.from(samples.keys()).sort());

    onMount(() => auxOutputsTracker.acquire());

    let selected: string | null = $state(null);

    $effect(() => {
        if (selected === null && availableKeys.length > 0) {
            selected = availableKeys[0];
        } else if (selected !== null && !availableKeys.includes(selected)) {
            selected = availableKeys[0] ?? null;
        }
    });

    const sample: AuxOutputSample | undefined = $derived(
        selected !== null ? samples.get(selected) : undefined,
    );

    const maxAbs = $derived(
        sample
            ? Array.from(sample.values).reduce(
                  (m, v) => Math.max(m, Math.abs(v)),
                  0,
              )
            : 0,
    );

    function fmt(v: number, digits = 4): string {
        if (!Number.isFinite(v)) return '—';
        return v.toFixed(digits);
    }

    function valueColour(v: number, maxAbs: number): string {
        const r = Math.abs(v) / Math.max(maxAbs, 1e-9);
        if (r > 0.8) return 'text-rose-700';
        if (r > 0.4) return 'text-amber-800';
        return 'text-slate-800';
    }

    function rowLabel(s: AuxOutputSample, i: number): string {
        if (s.names && i < s.names.length) return s.names[i];
        return String(i);
    }
</script>

<div class="text-xs font-sans space-y-3">
    {#if availableKeys.length === 0}
        <div class="text-slate-600 italic">
            No aux_outputs channels active.
        </div>
        <div class="text-[10px] text-slate-500 leading-snug">
            Channels register automatically from each contributor's
            <code>ContributorOutput.aux_outputs</code> declarations.
            Empty here means no contributor is emitting any.
        </div>
    {:else}
        <!-- Selector -->
        <div class="flex flex-wrap gap-1">
            {#each availableKeys as key (key)}
                <button
                    type="button"
                    class={[
                        'px-2 py-0.5 text-[10px] rounded border',
                        selected === key
                            ? 'bg-slate-200 border-slate-500 text-slate-900'
                            : 'bg-slate-100 border-slate-300 text-slate-600 hover:text-slate-950',
                    ].join(' ')}
                    onclick={() => (selected = key)}
                >
                    {key}
                </button>
            {/each}
        </div>

        {#if sample}
            <div class="text-[10px] text-slate-600">
                t = {fmt(sample.t, 2)} s ·
                {sample.kind} ·
                {sample.values.length} entries ·
                max |v| = {fmt(maxAbs, 4)}
                {#if sample.unit}· {sample.unit}{/if}
            </div>

            <!-- Bar-list rendering: label, value, sparkbar -->
            <div class="space-y-0.5 max-h-[60vh] overflow-y-auto">
                {#each Array.from(sample.values) as v, i (i)}
                    {@const colour = valueColour(v, maxAbs)}
                    {@const w = maxAbs > 0 ? Math.min(1, Math.abs(v) / maxAbs) : 0}
                    {@const isNeg = v < 0}
                    <div class="flex items-center gap-2 text-[10px]">
                        <span class="text-slate-600 w-12 text-right truncate">
                            {rowLabel(sample, i)}
                        </span>
                        <span class={`w-16 text-right font-mono tabular-nums ${colour}`}>
                            {fmt(v, 4)}
                        </span>
                        <div class="flex-1 relative h-2 bg-slate-200 rounded overflow-hidden">
                            <div class="absolute left-1/2 top-0 bottom-0 w-px bg-slate-400"></div>
                            <div
                                class={isNeg ? 'absolute top-0 bottom-0 bg-rose-600' : 'absolute top-0 bottom-0 bg-emerald-600'}
                                style:left={isNeg ? `${50 - w * 50}%` : '50%'}
                                style:width={`${w * 50}%`}
                            ></div>
                        </div>
                    </div>
                {/each}
            </div>
        {/if}
    {/if}
</div>
