<!--
  DiagnosticsPane — the statuses of /diagnostics (the plant, the scene node, the stand-in), one row
  each, ERROR first: the name, the level, the message and each key and value. Each message of a node
  replaces all the rows of that node; a node not heard for 3 s shows STALE (sim/stores/diagnostics).
  The rows are keyed by their place: two nodes (of a real boat, of FS2) can send the same status name.
-->
<script lang="ts">
    import { diagnostics, levelName } from '$lib/sim/stores/diagnostics';

    const LEVEL_CLASS: Record<string, string> = {
        OK: 'bg-emerald-100 text-emerald-800',
        WARN: 'bg-amber-100 text-amber-800',
        ERROR: 'bg-red-100 text-red-800',
        STALE: 'bg-slate-200 text-slate-700',
    };
</script>

<div class="text-xs font-sans space-y-2">
    {#if $diagnostics.length === 0}
        <div class="text-slate-600 italic">Waiting for /diagnostics…</div>
    {:else}
        {#each $diagnostics as row, i (i)}
            {@const level = levelName(row.level)}
            <section data-status={row.name} data-level={level} class="border-b border-slate-200 pb-1.5">
                <div class="flex items-center gap-2">
                    <span class="rounded px-1.5 py-0.5 text-[10px] font-semibold {LEVEL_CLASS[level] ?? ''}">{level}</span>
                    <span class="font-medium text-slate-900 truncate" title={row.hardwareId ? `${row.name} (${row.hardwareId})` : row.name}>{row.name}</span>
                </div>
                <div class="mt-0.5 text-[11px] text-slate-700">{row.message}</div>
                {#if row.values.length > 0}
                    <div class="mt-0.5 grid grid-cols-[auto_1fr] gap-x-3 text-[11px]">
                        {#each row.values as v, i (i)}
                            <div class="text-slate-600">{v.key}</div>
                            <div class="text-right font-mono tabular-nums break-all">{v.value}</div>
                        {/each}
                    </div>
                {/if}
            </section>
        {/each}
    {/if}
</div>
