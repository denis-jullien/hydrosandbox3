<!--
  DockEmpty — the dock with every panel closed: where to get them back.
-->
<script lang="ts">
    import { PanelsTopLeft, RotateCcw } from '@lucide/svelte';

    let { onReset }: { onReset: () => void } = $props();
</script>

<div class="flex h-full w-full items-center justify-center bg-slate-100">
    <div class="flex flex-col items-center gap-2 text-center">
        <PanelsTopLeft class="h-8 w-8 text-slate-300" />
        <div class="text-sm font-medium text-slate-700">No panels open</div>
        <div class="text-xs text-slate-500">Reopen one from Panels, or bring the whole layout back.</div>
        <button type="button" onclick={onReset}
            class="mt-1 flex h-7 items-center gap-1 rounded border border-slate-200 bg-white px-2 text-xs font-medium text-slate-800 hover:bg-slate-50">
            <RotateCcw class="h-3.5 w-3.5" /> Reset layout
        </button>
    </div>
</div>
