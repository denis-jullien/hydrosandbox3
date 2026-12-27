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
    let chip = $state<HTMLButtonElement>();
    let root = $state<HTMLElement>();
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
    const title = $derived((off ?? 'Start air on one unit at the next step of the plant (/fcs/plant/start_air)')
        + ($startAir.message ? `. Last reply: ${$startAir.message}` : ''));

    // The focused element goes away with the list, so the chip takes the focus.
    function close() {
        open = false;
        chip?.focus();
    }

    /** A press or the focus outside closes the list, and the focus stays where the user put it. */
    function leave(e: Event) {
        if (open && !root?.contains(e.target as Node)) open = false;
    }

    function choose(unit: string, side: '' | 'upper' | 'lower') {
        close();
        startAir.call({ unit, side });
    }
</script>

<!-- capture: before the dock, which restores a maximized panel at an Escape that nothing took -->
<svelte:window onkeydowncapture={(e) => { if (open && e.key === 'Escape') { e.preventDefault(); close(); } }}
    onpointerdowncapture={leave} onfocusincapture={leave} />

{#if $startAir.available}
    <!-- not positioned: the list (absolute, below the chip) takes its right edge and its width from
         the bar of the panel, so the panel does not cut the names of the units -->
    <div bind:this={root}>
        <!-- while a call waits: aria-disabled, because a disabled button loses the focus -->
        <button type="button" data-start-air bind:this={chip} aria-expanded={open} {title}
            disabled={off !== null} aria-disabled={off !== null || $startAir.phase === 'pending'}
            onclick={() => { if ($startAir.phase !== 'pending') open = !open; }}
            class="block h-full px-2 py-1 rounded-md border font-mono text-[11px] backdrop-blur-sm transition-colors {TONE[$startAir.phase]}">
            {LABEL[$startAir.phase]}
        </button>
        {#if open && units}
            <div data-start-air-list class="absolute right-0 z-10 mt-2 max-h-[min(20rem,calc(100cqh-5rem))] w-max max-w-full overflow-auto rounded-md border border-slate-700 bg-slate-900/90 p-2 font-mono text-[11px] text-slate-200 backdrop-blur-sm space-y-1">
                {#each units.units as unit, i (unit)}
                    <div class="flex items-center justify-between gap-3">
                        <span class="text-slate-400">{unit}</span>
                        <div class="flex gap-1">
                            {#each [['', 'low-pressure side'], ['upper', units.upper_side[i]], ['lower', units.lower_side[i]]] as const as [side, word] (side)}
                                <button type="button" data-unit={unit} data-side={side} aria-label="{unit}: {word}" onclick={() => choose(unit, side)}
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
