<!--
  AirChip — in the toolbar beside the diagnostics chip: the air of the plant (ventilation.ts,
  /fcs/plant/ventilation). First a chip that does not shrink: the counts of the units with air and
  with near air, or "ventilation off". Then a row with one chip for each unit, which scrolls and which
  a narrow toolbar gives no width: so the counts are there for one unit too, and their title has each
  line. Near air is amber. With no message there is no chip, thus none on a real boat.
-->
<script lang="ts">
    import { airLabels, ventilation } from '$lib/vessel/ventilation';

    const on = $derived($ventilation?.on ?? false);
    const labels = $derived($ventilation ? airLabels($ventilation) : []);
    const near = $derived(labels.filter((l) => l.warn).length);
    const air = $derived(labels.length - near);
    const counts = $derived(!on ? labels[0]?.text
        : [air ? `AIR ${air}` : '', near ? `NEAR ${near}` : ''].filter(Boolean).join(' · '));

    const chip = (warn: boolean) => `flex h-7 shrink-0 items-center rounded-md border px-2 text-xs font-medium whitespace-pre ${warn
        ? 'border-amber-300 bg-amber-50 text-amber-800' : 'border-slate-300 bg-white text-slate-800'}`;
</script>

{#if labels.length}
    <span data-air-counts class={chip(on && air === 0)} title={labels.map((l) => l.text).join('\n')}>{counts}</span>
    {#if on}
        <!-- no scroll bar: it cut the chips in the 36 px of the toolbar; the row still scrolls -->
        <div class="flex min-w-0 gap-2 overflow-x-auto [scrollbar-width:none]">
            {#each labels as { text, warn }, i (i)}
                <span data-air-chip class={chip(warn)}>{text}</span>
            {/each}
        </div>
    {/if}
{/if}
