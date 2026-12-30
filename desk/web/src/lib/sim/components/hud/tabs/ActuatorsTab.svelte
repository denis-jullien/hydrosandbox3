<!--
  Per-actuator table for the diagnostics panel, by thing name.

  Positions come from `/joint_states` (servoTracker, rad → shown in degrees). The load about the
  axis of each joint and flap comes from `/fcs/view/hinges` (vessel/hingeLoads): the plant sends it
  only while this pane is open or a plot uses it.
-->
<script lang="ts">
    import { servoTracker } from '$lib/sim/stores/servoTracker';
    import { hingeLoads } from '$lib/vessel/hingeLoads';

    const positions = $derived([...$servoTracker.positions]);
    const latticeOnly = $derived([...$hingeLoads.values()].some((l) => l.latticeOnly));

    /** Three digits or more: a load goes from 0.1 N·m (SiFly) to some kN·m (POC). */
    function fmt(v: number | undefined): string {
        if (v === undefined || !Number.isFinite(v)) return '—';
        const size = Math.abs(v);
        return v.toFixed(size < 10 ? 2 : size < 100 ? 1 : 0);
    }
</script>

<div class="text-xs font-sans space-y-2">
    {#if positions.length === 0}
        <div class="text-slate-600 italic">
            Waiting for /joint_states…
        </div>
    {:else}
        <div class="text-[10px] text-slate-600 uppercase tracking-wider">
            {positions.length} actuators
        </div>
        <table class="w-full text-[11px]">
            <thead class="text-[10px] uppercase text-slate-600 border-b border-slate-200">
                <tr>
                    <th class="text-left py-1 pr-2">name</th>
                    <th class="text-right py-1 px-1">angle °</th>
                    <th class="text-right py-1 px-1" title="Load about the axis, positive toward a positive angle">load N·m</th>
                    <th class="text-right py-1 px-1" title="The largest load since this pane opened or the plant had a reset">peak</th>
                    <th class="text-right py-1 pl-1" title="Check value of the lattice for a flap">lattice</th>
                </tr>
            </thead>
            <tbody>
                {#each positions as [name, rad] (name)}
                    {@const l = $hingeLoads.get(name)}
                    <tr class="border-b border-slate-200">
                        <td class="py-1 pr-2 text-slate-800 truncate" title={name}>{name}</td>
                        <td class="text-right py-1 px-1 font-mono tabular-nums">{((rad * 180) / Math.PI).toFixed(1)}</td>
                        <td class="text-right py-1 px-1 font-mono tabular-nums">{fmt(l?.load)}{l?.latticeOnly ? '*' : ''}</td>
                        <td class="text-right py-1 px-1 font-mono tabular-nums">{fmt(l?.peak)}</td>
                        <td class="text-right py-1 pl-1 font-mono tabular-nums text-slate-600">{fmt(l?.lattice)}</td>
                    </tr>
                {/each}
            </tbody>
        </table>
        <div class="text-[10px] text-slate-600 leading-snug">
            Load about the axis, positive toward a positive angle: the actuator holds the opposite.
            Joint: water, buoyancy, weight and inertia of all that it carries. Flap: water only, for a
            sealed hinge gap, with no friction of the hinge.
            {#if latticeOnly}* Value of the lattice: this surface has no section table.{/if}
        </div>
    {/if}
</div>
