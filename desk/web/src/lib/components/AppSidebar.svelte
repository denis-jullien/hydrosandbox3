<script lang="ts">
    import { telemetry } from '$lib/stores/telemetry';
    import { simParams } from '$lib/stores/sim-params';
    import { controllerNodes, controllerParams } from '$lib/vessel/controllerParams';
    import { waveNode } from '$lib/vessel/nodeParams';
    import ParamCard from './ParamCard.svelte';
    import { paramFilter } from '$lib/params/view';
    import { trackedSource } from '$lib/params';
    import { canopenSource, nodeSource, simSource } from '$lib/params/adapters';
    import { Separator } from "$lib/components/ui/separator";
    import { Input } from "$lib/components/ui/input";
    import { Sidebar, SidebarHeader, SidebarContent } from "$lib/components/ui/sidebar";
    import { HoverCard, HoverCardTrigger, HoverCardContent } from "$lib/components/ui/hover-card";

    const waves = trackedSource('node:fcs_waves', () => nodeSource('node:fcs_waves', 'Waves', waveNode));
    const sim = trackedSource('sim', () => simSource(simParams));
    const canopen = trackedSource('canopen', () => canopenSource(telemetry));
    const controller = (node: string) =>
        trackedSource(`node:${node}`, () => nodeSource(`node:${node}`, node.replace(/^fcs_|_controller$/g, '') + ' controller', controllerParams(node)));

    // Status Logic
    $: connectionStates = Object.entries($telemetry.connections);
    $: allConnected = connectionStates.every(([_, status]) => status);
    $: anyConnected = connectionStates.some(([_, status]) => status);
    $: statusColor = allConnected ? "text-emerald-600" : (anyConnected ? "text-amber-500" : "text-red-500");
    $: statusText = allConnected ? "ONLINE" : (anyConnected ? "PARTIAL" : "OFFLINE");
</script>

<Sidebar class="border-r border-slate-200 bg-white">
    <SidebarHeader class="bg-white p-4">
        <h2 class="text-lg font-bold text-slate-900">FCS Monitor</h2>
        <div class="flex items-center gap-2 text-xs">
            <span class="text-slate-500">System:</span>
            <HoverCard>
                <HoverCardTrigger>
                    <button class="{statusColor} font-bold hover:underline cursor-help">
                        {statusText}
                    </button>
                </HoverCardTrigger>
                <HoverCardContent class="w-60 bg-white border-slate-200">
                    <div class="space-y-2">
                        <h4 class="text-sm font-semibold text-slate-900">Connection Details</h4>
                        <div class="space-y-1">
                            {#each connectionStates as [url, isUp]}
                                <div class="flex items-center justify-between text-xs">
                                    <span class="text-slate-500 truncate max-w-[120px]">{url.replace('ws://', '')}</span>
                                    <span class={isUp ? "text-emerald-600" : "text-red-500"}>{isUp ? '●' : '○'}</span>
                                </div>
                            {/each}
                        </div>
                    </div>
                </HoverCardContent>
            </HoverCard>
        </div>
    </SidebarHeader>
    <Separator class="bg-slate-200" />
    
    <SidebarContent class="bg-white">
        <div class="px-4 pt-3">
            <Input type="search" placeholder="Filter parameters" class="h-9 text-sm" bind:value={$paramFilter} />
        </div>
        {#each $controllerNodes as node (node)}
            <ParamCard source={controller(node)} />
        {/each}
        <ParamCard source={waves} />
        <ParamCard source={sim} perGroup />
        <ParamCard source={canopen} perGroup />
        {#if !$telemetry.config && $simParams.descriptors.length === 0 && $controllerNodes.length === 0}
            <div class="p-4 text-slate-500 text-sm text-center">
                Waiting for configuration...
            </div>
        {/if}
    </SidebarContent>
</Sidebar>