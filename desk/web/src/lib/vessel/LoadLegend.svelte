<!--
  LoadLegend — the colour key of the load paint (key G, overlay.ts): the colours, the range and the unit.
-->
<script lang="ts">
    import { LOAD_COLOURS, loadPaint, type LoadSignal } from './overlay';
    import { NO_FLOW_TEXT } from './vortices';

    const MISSING: Record<LoadSignal, string> = { force: '', cl: 'No value: the craft has no section tables', gamma: NO_FLOW_TEXT };
    const TITLE: Record<LoadSignal, string> = { force: 'strip force per metre of span', cl: 'strip lift coefficient', gamma: 'ring circulation' };
    const load = $derived($loadPaint);
    const kilo = $derived(load?.signal === 'force' && load.range >= 1000);
    const top = $derived(load ? `${kilo ? load.range / 1000 : load.range}` : '');
</script>

{#if load}
    <div class="rounded-md border border-slate-700 bg-slate-900/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-200 backdrop-blur-sm">
        <div class="mb-1 text-[10px] uppercase tracking-wider text-slate-400">{TITLE[load.signal]}</div>
        {#if load.rgba}
            <div class="h-2 w-44 rounded-sm" style="background: linear-gradient(to right, {LOAD_COLOURS[load.signal].map((c) => `rgb(${c.join(',')})`).join(', ')})"></div>
            <div class="mt-0.5 flex justify-between tabular-nums">
                <span>{load.signal === 'force' ? '0' : `−${top}`}</span>
                <span class="text-slate-400">{load.signal === 'cl' ? '' : load.signal === 'gamma' ? 'm²/s' : kilo ? 'kN/m' : 'N/m'}</span>
                <span>{load.signal === 'force' ? '' : '+'}{top}</span>
            </div>
        {:else}
            <span class="text-slate-400">{load.missing ? MISSING[load.signal] : 'Waiting for the loads…'}</span>
        {/if}
    </div>
{/if}
