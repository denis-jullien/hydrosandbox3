<!--
  FailureChip — beside the start-air chip while the bridge offers the plant's /fcs/plant/fail: a list of
  the things and the sensors of /fcs/plant/failures, each with its modes. A choice starts the failure at
  the next step; it stays until the reset. The chip is red and gives the number of failures while one acts;
  its title and the list name them. It stays short: a longer one put the reset out of a narrow viewer. The
  list stays open after a choice, so more than one failure can be started.
-->
<script lang="ts">
    import { fail, failures } from '$lib/vessel/failures';

    const WORDS: Record<string, string> = {
        hold: 'stays where it is', low: 'goes to its lower limit', high: 'goes to its upper limit',
        off: 'is not driven', silent: 'gives no samples', frozen: 'repeats its last value',
    };

    let open = $state(false);
    let reason = $state('');
    let chip = $state<HTMLButtonElement>();
    let root = $state<HTMLElement>();
    const active = $derived($failures?.active ?? []);
    const text = $derived(active.map((f) => `${f.name} ${f.mode}`).join(', '));
    const label = $derived(active.length === 0 ? 'failure' : `${active.length} failure${active.length === 1 ? '' : 's'}`);
    const title = $derived(!$failures ? 'no list of failures from the plant'
        : active.length ? `Failures until the reset: ${text}`
        : 'Start a failure of a thing or a sensor at the next step of the plant (/fcs/plant/fail)');
    $effect(() => {
        if (!$failures || !$fail.available) open = false;
    });
    $effect(() => {
        if ($fail.phase === 'failed') reason = $fail.message;   // it stays until the next choice
    });

    const activeMode = (name: string, modes: string[]) => active.find((f) => f.name === name && modes.includes(f.mode))?.mode;

    /** A press or the focus outside closes the list, and the focus stays where the user put it. */
    function leave(e: Event) {
        if (open && !root?.contains(e.target as Node)) open = false;
    }

    function choose(name: string, mode: string) {
        reason = '';
        fail.start(name, mode);
    }
</script>

<!-- capture: before the dock, which restores a maximized panel at an Escape that nothing took -->
<svelte:window onkeydowncapture={(e) => { if (open && e.key === 'Escape') { e.preventDefault(); open = false; chip?.focus(); } }}
    onpointerdowncapture={leave} onfocusincapture={leave} />

{#if $fail.available}
    <!-- not positioned: the list takes its place from the bar of the panel, as that of StartAir -->
    <div bind:this={root}>
        <button type="button" data-failure bind:this={chip} aria-expanded={open} {title} disabled={!$failures}
            onclick={() => { open = !open; reason = ''; }}
            class="block h-full px-2 py-1 rounded-md border font-mono text-[11px] backdrop-blur-sm transition-colors {active.length
                ? 'bg-red-500/25 border-red-400/60 text-red-50'
                : 'bg-slate-900/70 border-slate-700 text-slate-400 enabled:hover:text-slate-100 disabled:opacity-50'}">
            {label}
        </button>
        {#if open && $failures}
            <div data-failure-list class="absolute right-0 z-10 mt-2 max-h-[min(20rem,calc(100cqh-5rem))] w-max max-w-full overflow-auto rounded-md border border-slate-700 bg-slate-900/90 p-2 font-mono text-[11px] text-slate-200 backdrop-blur-sm space-y-1">
                {#if reason}
                    <div role="status" data-failure-reason class="max-w-[24rem] text-red-200">{reason}</div>
                {/if}
                {#each $failures.can as { name, modes } (name)}
                    {@const failed = activeMode(name, modes)}
                    <div class="flex items-center justify-between gap-3">
                        <span class={failed ? 'text-red-200' : 'text-slate-400'}>{name}</span>
                        <div class="flex gap-1">
                            {#each modes as mode (mode)}
                                <button type="button" data-name={name} data-mode={mode} title="{name} {WORDS[mode] ?? mode}"
                                    aria-label="{name}: {mode}" aria-pressed={failed === mode}
                                    disabled={failed !== undefined || $fail.phase === 'pending'} onclick={() => choose(name, mode)}
                                    class="rounded border px-1.5 py-0.5 {failed === mode ? 'border-red-400/60 bg-red-500/25 text-red-50'
                                        : 'border-slate-700 text-slate-300 enabled:hover:bg-slate-700 enabled:hover:text-slate-50 disabled:opacity-40'}">
                                    {mode}
                                </button>
                            {/each}
                        </div>
                    </div>
                {/each}
            </div>
        {/if}
    </div>
{/if}
