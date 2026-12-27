<!--
  AirChip — in the toolbar beside the diagnostics chip: the air of the plant (ventilation.ts,
  /fcs/plant/ventilation), one chip for each line. Near air is amber. With no message there is no
  chip, thus none on a real boat.
-->
<script lang="ts">
    import { airLabels, ventilation } from '$lib/vessel/ventilation';

    const labels = $derived($ventilation ? airLabels($ventilation) : []);
</script>

{#if labels.length}
    <!-- no scroll bar: it cut the chips in the 36 px of the toolbar; the row still scrolls -->
    <div class="flex min-w-0 gap-2 overflow-x-auto [scrollbar-width:none]" title={labels.map((l) => l.text).join('\n')}>
        {#each labels as { text, warn }, i (i)}
            <span data-air-chip class="flex h-7 shrink-0 items-center rounded-md border px-2 text-xs font-medium whitespace-pre {warn
                ? 'border-amber-300 bg-amber-50 text-amber-800' : 'border-slate-300 bg-white text-slate-800'}">{text}</span>
        {/each}
    </div>
{/if}
