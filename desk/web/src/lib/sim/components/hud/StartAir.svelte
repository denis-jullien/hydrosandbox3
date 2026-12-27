<!--
  StartAir — beside the reset chip while the bridge offers the plant's /fcs/plant/start_air: a list
  of the units of /fcs/plant/ventilation, each with its low-pressure side and its two sides by their
  words ("upper" of a rudder is port or starboard). A choice starts air at the next step of the
  plant; the reply is shown on the chip as that of the reset. It is not a prediction of a start.
-->
<script module lang="ts">
    import { createPlantCall } from '$lib/ros/plantCall';

    const startAir = createPlantCall('/fcs/plant/start_air', 10_000);
</script>

<script lang="ts">
    import { ventilation } from '$lib/vessel/ventilation';

    let open = $state(false);
    const units = $derived($ventilation?.on ? $ventilation : null);
    const off = $derived(!$ventilation ? 'no ventilation data from the plant'
        : !$ventilation.on ? 'ventilation is off: start the plant with ventilation:=on' : null);
    // a list that cannot be used closes, and stays closed
    $effect(() => {
        if (!units || !$startAir.available) open = false;
    });

    const LABEL = { idle: 'start air', pending: 'starting air…', done: 'start air ✓', failed: 'start air failed' } as const;
    const TONE = {
        idle: 'bg-slate-900/70 border-slate-700 text-slate-400 enabled:hover:text-slate-100 disabled:opacity-50',
        pending: 'bg-amber-500/25 border-amber-400/60 text-amber-50',
        done: 'bg-emerald-500/25 border-emerald-400/60 text-emerald-50',
        failed: 'bg-red-500/25 border-red-400/60 text-red-50',
    } as const;
    const title = $derived(off ?? (`Start air on one unit at the next step of the plant (/fcs/plant/start_air)`
        + ($startAir.message ? `: ${$startAir.message}` : '')));

    function choose(unit: string, side: '' | 'upper' | 'lower') {
        open = false;
        startAir.call({ unit, side });
    }
</script>

{#if $startAir.available}
    <div class="relative">
        <button type="button" data-start-air aria-expanded={open} {title}
            disabled={off !== null || $startAir.phase === 'pending'} onclick={() => open = !open}
            class="px-2 py-1 rounded-md border font-mono text-[11px] backdrop-blur-sm transition-colors {TONE[$startAir.phase]}">
            {LABEL[$startAir.phase]}
        </button>
        {#if open && units}
            <div class="absolute right-0 top-full z-10 mt-2 max-h-80 w-max overflow-y-auto rounded-md border border-slate-700 bg-slate-900/90 p-2 font-mono text-[11px] text-slate-200 backdrop-blur-sm space-y-1">
                {#each units.units as unit, i (unit)}
                    <div class="flex items-center justify-between gap-3">
                        <span class="text-slate-400">{unit}</span>
                        <div class="flex gap-1">
                            {#each [['', 'low-pressure side'], ['upper', units.upper_side[i]], ['lower', units.lower_side[i]]] as const as [side, word] (side)}
                                <button type="button" data-unit={unit} data-side={side} onclick={() => choose(unit, side)}
                                    class="rounded border border-slate-700 px-1.5 py-0.5 text-slate-300 hover:bg-slate-700 hover:text-slate-50">
                                    {word}
                                </button>
                            {/each}
                        </div>
                    </div>
                {/each}
            </div>
        {/if}
    </div>
{/if}
