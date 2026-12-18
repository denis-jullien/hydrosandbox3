<!--
  DiagnosticsChip — in the toolbar while a status of /diagnostics is ERROR or WARN (ruling R-T11b: an
  ERROR is seen with the Diagnostics pane closed); a click opens the pane.
-->
<script lang="ts">
    import { Button } from '$lib/components/ui/button';
    import { diagnosticsAlarm } from '$lib/sim/stores/diagnostics';
    import { workspace } from './store';
    import type { PaneInfo } from './layout';

    const DIAGNOSTICS_PANE = 'diag:diagnostics';
    let { panes }: { panes: PaneInfo[] } = $props();
    const label = $derived($diagnosticsAlarm.errors > 0
        ? `${$diagnosticsAlarm.errors} error${$diagnosticsAlarm.errors > 1 ? 's' : ''}`
        : `${$diagnosticsAlarm.warnings} warning${$diagnosticsAlarm.warnings > 1 ? 's' : ''}`);
</script>

{#if $diagnosticsAlarm.errors > 0 || $diagnosticsAlarm.warnings > 0}
    <Button variant="outline" size="sm" data-diagnostics-chip
        title="Open the Diagnostics pane (/diagnostics)" onclick={() => workspace.reopen(DIAGNOSTICS_PANE, panes)}
        class="h-7 gap-1 text-xs {$diagnosticsAlarm.errors > 0 ? 'border-red-300 bg-red-50 text-red-700' : 'border-amber-300 bg-amber-50 text-amber-800'}">
        {label}
    </Button>
{/if}
