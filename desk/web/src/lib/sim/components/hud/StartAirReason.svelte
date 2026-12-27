<!--
  StartAirReason — below the chips of the toolbar: why the last start of air gave no air (startAir.ts).
  It is in the flow, so it covers no control, and it has no width of its own (w-0): it wraps in the
  width of the chips, or of the panel when the chips are wider (100cqw less the two insets of the bar),
  and the bar keeps its place.
-->
<script lang="ts">
    import { startAirReason } from '$lib/vessel/startAir';
</script>

<div role="status" class="pointer-events-none flex w-0 min-w-[min(100%,calc(100cqw-1.5rem))] self-start empty:hidden">
    {#if $startAirReason}
        <div data-start-air-reason class="rounded-md border border-red-400/60 bg-slate-900/90 px-2 py-1 font-mono text-[11px] text-red-100 backdrop-blur-sm">
            {$startAirReason}
        </div>
    {/if}
</div>
