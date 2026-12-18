<!--
  VesselWarnings — what of the vessel did not load (a display mesh: ruling R-T10), one line each,
  above the bottom of the viewer; the vessel is drawn without it. Keyed by index: two display
  meshes of one file can give the same line.
-->
<script lang="ts">
    let { warnings }: { warnings: readonly string[] } = $props();
</script>

{#if warnings.length}
    <div class="absolute bottom-14 left-1/2 -translate-x-1/2 z-20 pointer-events-none space-y-1">
        {#each warnings as warning, i (i)}
            <div class="bg-amber-900/85 text-amber-50 px-3 py-1.5 rounded font-mono text-xs">{warning}</div>
        {/each}
    </div>
{/if}
