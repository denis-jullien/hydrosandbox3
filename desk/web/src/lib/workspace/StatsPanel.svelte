<!--
  StatsPanel — the attitude visualizer (the Pitch and Roll cards' fields; the craft of /fcs/scene) and the six stat cards, each
  showing the field Configure Graphs picked for it. The Target card with no field picked shows the height
  setpoint of the controller node (its `height` parameter, when its unit is m). The visualizer (a WebGL canvas drawing every frame)
  is mounted only while the panel is visible: a hidden panel costs no GPU.
-->
<script lang="ts">
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import BoatScene from '$lib/components/BoatScene.svelte';
    import { vesselScene } from '$lib/vessel/scene';
    import MiniStat from '$lib/components/MiniStat.svelte';
    import { STAT_CARDS, STAT_ROLES, type StatRole } from '$lib/types';
    import { statStatusLook } from '$lib/statStatus';
    import { statField } from '$lib/stores/graphFields';
    import { setpointsByKey } from '$lib/vessel/controllerParams';
    import { displayUnit } from '$lib/params/units';

    let { visible }: { visible: boolean } = $props();
    // A card's key may be a pattern (the sensor name is the craft's): the first field that it matches.
    const field = (role: StatRole): number | undefined => $telemetry.current[statField($graphConfig.stats[role], $graphConfig.availableFields)];
    /** The height setpoint of the controller in m, or undefined (none, or declared in another unit). */
    const heightSetpoint = $derived.by(() => {
        const s = $setpointsByKey.get('height');
        if (!s) return undefined;
        const shown = displayUnit(s.unit);
        return shown.unit === 'm' ? s.value / shown.scale : undefined;
    });
    const value = (role: StatRole): number | undefined =>
        role === 'target' && !$graphConfig.stats.target ? heightSetpoint : field(role);
</script>

<!-- Six cards in a row when the pane is wide, three per row when narrow (a container query). -->
<div class="@container flex h-full w-full overflow-hidden bg-white">
    <div class="relative w-[38%] max-w-[350px] min-w-[140px] shrink-0 border-r border-slate-200 bg-slate-100/50">
        {#if visible}
            <BoatScene pitch={value('pitch') || 0} roll={value('roll') || 0} vessel={$vesselScene.vessel} />
        {/if}
        <div class="pointer-events-none absolute bottom-2 left-2 font-mono text-[10px] text-slate-600">ATTITUDE VISUALIZER</div>
    </div>
    <div class="grid min-w-0 flex-1 grid-cols-3 items-center @3xl:grid-cols-6">
        {#each STAT_ROLES as role (role)}
            {#if role === 'status'}
                {@const look = statStatusLook(value(role))}
                <MiniStat label={STAT_CARDS[role].label} value={value(role)} text={look.text} unit={STAT_CARDS[role].unit} color={look.color} />
            {:else}
                <MiniStat label={STAT_CARDS[role].label} value={value(role)} unit={STAT_CARDS[role].unit} color={STAT_CARDS[role].color} />
            {/if}
        {/each}
    </div>
</div>
