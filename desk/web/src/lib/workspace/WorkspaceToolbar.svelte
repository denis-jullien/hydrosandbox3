<!--
  WorkspaceToolbar — the sidebar toggle, the bridge connection, live / paused and the plots' window
  (PlotLiveControls), the diagnostics chip (an ERROR or a WARN of /diagnostics), the air of the plant
  (AirChip), the Layout menu (3D, Plots, Both; Reset: Both with every closed panel back, the diagnostics
  closed), the Panels menu (closed panels to reopen), Configure Graphs and Graphics (side drawers).
-->
<script lang="ts">
    import { DropdownMenu } from 'bits-ui';
    import { GripVertical, LayoutGrid, PanelsTopLeft, SlidersHorizontal } from '@lucide/svelte';
    import { allManagerPaneIds } from '@svgrid/grid';
    import { SidebarTrigger } from '$lib/components/ui/sidebar';
    import { Separator } from '$lib/components/ui/separator';
    import { Button } from '$lib/components/ui/button';
    import { drawers } from '$lib/stores/drawers';
    import { rosConnection } from '$lib/stores/ros-connection';
    import PlotLiveControls from './PlotLiveControls.svelte';
    import DiagnosticsChip from './DiagnosticsChip.svelte';
    import AirChip from './AirChip.svelte';
    import { workspace } from './store';
    import { PRESETS, type PaneInfo, type PresetName } from './layout';

    let { panes }: { panes: PaneInfo[] } = $props();
    const shown = $derived(new Set(allManagerPaneIds($workspace.dock)));
    const PRESET_LABEL: Record<PresetName, string> = { '3d': '3D', plots: 'Plots', both: 'Both' };
    const triggerClass = 'flex h-7 items-center gap-1 rounded border border-slate-200 px-2 text-xs font-medium text-slate-800 hover:bg-slate-50';
    const menuClass = 'z-50 min-w-44 rounded-md border border-slate-200 bg-white p-1 text-sm text-slate-900 shadow-md';
    const itemClass = 'flex h-8 cursor-default items-center gap-2 rounded px-2 outline-none select-none data-[disabled]:text-slate-400 data-[highlighted]:bg-slate-100';
</script>

<div class="flex h-9 shrink-0 items-center gap-2 border-b border-slate-200 bg-white px-2">
    <SidebarTrigger class="h-7 w-7" />
    <PlotLiveControls connected={$rosConnection.connected} />
    <DiagnosticsChip {panes} />
    <AirChip />
    <div class="flex-1"></div>
    <DropdownMenu.Root>
        <DropdownMenu.Trigger class={triggerClass}><LayoutGrid class="h-3.5 w-3.5" /> Layout</DropdownMenu.Trigger>
        <DropdownMenu.Portal>
            <DropdownMenu.Content class={menuClass} align="end" sideOffset={4}>
                {#each PRESETS as name (name)}
                    <DropdownMenu.Item class={itemClass} onSelect={() => workspace.preset(name, panes)}>{PRESET_LABEL[name]}</DropdownMenu.Item>
                {/each}
                <DropdownMenu.Separator class="my-1 h-px bg-slate-200" />
                <DropdownMenu.Item class={itemClass} onSelect={() => workspace.reset(panes)}>Reset (closed panels back)</DropdownMenu.Item>
            </DropdownMenu.Content>
        </DropdownMenu.Portal>
    </DropdownMenu.Root>
    <DropdownMenu.Root>
        <DropdownMenu.Trigger class={triggerClass}><PanelsTopLeft class="h-3.5 w-3.5" /> Panels</DropdownMenu.Trigger>
        <DropdownMenu.Portal>
            <DropdownMenu.Content class={menuClass} align="end" sideOffset={4}>
                {#each panes as p (p.id)}
                    <DropdownMenu.Item class={itemClass} disabled={shown.has(p.id)} onSelect={() => workspace.reopen(p.id, panes)}>
                        <span class="w-3 text-emerald-700">{shown.has(p.id) ? '✓' : ''}</span>{p.title}
                    </DropdownMenu.Item>
                {/each}
            </DropdownMenu.Content>
        </DropdownMenu.Portal>
    </DropdownMenu.Root>
    <Separator orientation="vertical" class="h-4 bg-slate-200" />
    <Button variant="outline" size="sm" aria-pressed={$drawers.open === 'graphs'} title="Configure Graphs" onclick={() => drawers.toggle('graphs')}
        class="h-7 gap-1 text-xs {$drawers.open === 'graphs' ? 'bg-slate-100' : ''}">
        <!-- a narrow window: the icon only, or the diagnostics and the air push Graphics out of view -->
        <GripVertical class="h-3 w-3" /> <span class="max-[1200px]:sr-only">Configure Graphs</span>
    </Button>
    <Button variant="outline" size="sm" aria-pressed={$drawers.open === 'graphics'} onclick={() => drawers.toggle('graphics')}
        class="h-7 gap-1 text-xs {$drawers.open === 'graphics' ? 'bg-slate-100' : ''}">
        <SlidersHorizontal class="h-3 w-3" /> Graphics
    </Button>
    <div class="pl-1 font-mono text-[10px] text-slate-500">FCS-DASH-V2</div>
</div>
