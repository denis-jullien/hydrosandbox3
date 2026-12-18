<!--
  WorkspacePanels — every panel mounted once, here in a hidden parking area (1024 × 768, off screen),
  and moved into the dock's slot showing its pane (workspace/portals): a drag, a float or an auto-hide
  never rebuilds a panel (the viewer's WebGPU renderer included). Each panel knows whether it is visible.
-->
<script lang="ts">
    import { fromStore } from 'svelte/store';
    import type { Portals } from './portals';
    import { graphConfig } from '$lib/stores/graph-config';
    import { DIAG_PANES, plotPaneId } from './layout';
    import ControllerPanel from '$lib/inspect/ControllerPanel.svelte';
    import InspectorPanel from '$lib/inspect/InspectorPanel.svelte';
    import ViewerPanel from '$lib/sim/components/ViewerPanel.svelte';
    import StatsPanel from './StatsPanel.svelte';
    import RangerPanel from './RangerPanel.svelte';
    import PlotPanel from './PlotPanel.svelte';
    import DiagPane from '$lib/sim/components/hud/DiagPane.svelte';

    let { portals }: { portals: Portals } = $props();
    const visible = $derived(fromStore(portals.visible));
    const diagView = (id: string) => id.replace('diag:', '') as 'actuators' | 'sensors' | 'plant' | 'diagnostics';
</script>

<div class="pointer-events-none invisible fixed top-0 -left-[20000px] h-[768px] w-[1024px]" aria-hidden="true">
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('viewer')}><ViewerPanel visible={visible.current.get('viewer') ?? false} /></div></div>
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('stats')}><StatsPanel visible={visible.current.get('stats') ?? false} /></div></div>
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('ranger')}><RangerPanel visible={visible.current.get('ranger') ?? false} /></div></div>
    {#each $graphConfig.plots as plot (plot.id)}
        {@const id = plotPaneId(plot.id)}
        <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body(id)}><PlotPanel {plot} visible={visible.current.get(id) ?? false} /></div></div>
    {/each}
    {#each DIAG_PANES as p (p.id)}
        <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body(p.id)}><DiagPane kind={diagView(p.id)} visible={visible.current.get(p.id) ?? false} /></div></div>
    {/each}
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('inspect:controller')}><ControllerPanel visible={visible.current.get('inspect:controller') ?? false} /></div></div>
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('inspect:inspector')}><InspectorPanel visible={visible.current.get('inspect:inspector') ?? false} /></div></div>
</div>
