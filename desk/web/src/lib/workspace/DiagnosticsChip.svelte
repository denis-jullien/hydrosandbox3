<!--
  DiagnosticsChip — in the toolbar while a status of /diagnostics is ERROR, STALE or WARN (ruling R-T11b:
  an ERROR is seen with the Diagnostics pane closed; a dead plant turns STALE and must be seen too). Its
  colour is that of the highest of ERROR (red) > STALE (grey) > WARN (amber): a common WARN must not
  hide a stale plant. Its text gives each count that is not 0. A click opens the pane.
-->
<script lang="ts">
    import { Button } from '$lib/components/ui/button';
    import { diagnosticsAlarm } from '$lib/sim/stores/diagnostics';
    import { workspace } from './store';
    import type { PaneInfo } from './layout';

    const DIAGNOSTICS_PANE = 'diag:diagnostics';
    let { panes }: { panes: PaneInfo[] } = $props();
    const count = (n: number, word: string): string => `${n} ${word}${n > 1 && word !== 'stale' ? 's' : ''}`;
    const label = $derived([
        [$diagnosticsAlarm.errors, 'error'], [$diagnosticsAlarm.stale, 'stale'], [$diagnosticsAlarm.warnings, 'warning'],
    ].filter(([n]) => (n as number) > 0).map(([n, word]) => count(n as number, word as string)).join(' · '));
    const colour = $derived($diagnosticsAlarm.errors > 0 ? 'border-red-300 bg-red-50 text-red-700'
        : $diagnosticsAlarm.stale > 0 ? 'border-slate-300 bg-slate-100 text-slate-700'
        : 'border-amber-300 bg-amber-50 text-amber-800');
</script>

{#if label}
    <Button variant="outline" size="sm" data-diagnostics-chip
        title="Open the Diagnostics pane (/diagnostics)" onclick={() => workspace.reopen(DIAGNOSTICS_PANE, panes)}
        class="h-7 gap-1 text-xs {colour}">
        {label}
    </Button>
{/if}
