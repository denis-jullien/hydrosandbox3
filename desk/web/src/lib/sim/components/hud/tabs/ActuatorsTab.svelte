<!--
  Per-actuator table for the diagnostics panel.

  Positions come from `/joint_states` (servoTracker: the simulator's
  measured servo positions by URDF joint name, rad → shown in degrees).
  Per flap, the aero hinge torque comes from the `ll_core/hinge_torques`
  aux sample on `/fcs/aux/*` (`names` = flap joint names); actuators
  without an entry there show "—".
-->
<script lang="ts">
    import { onMount } from 'svelte';
    import { servoTracker } from '$lib/sim/stores/servoTracker';
    import { auxOutputsTracker } from '$lib/sim/stores/auxOutputsTracker';

    const HINGE_TORQUES = 'll_core/hinge_torques';

    onMount(() => auxOutputsTracker.acquire());

    const positions = $derived([...$servoTracker.positions]);
    const hinge = $derived($auxOutputsTracker.samples.get(HINGE_TORQUES));
    const hingeByName = $derived.by(() => {
        const out = new Map<string, number>();
        if (!hinge) return out;
        hinge.names.forEach((name, i) => {
            if (i < hinge.values.length) out.set(name, hinge.values[i]);
        });
        return out;
    });

    function fmt(v: number | undefined, digits = 2): string {
        if (v === undefined || !Number.isFinite(v)) return '—';
        return v.toFixed(digits);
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
                    <th class="text-right py-1 px-1">δ</th>
                    <th class="text-right py-1 pl-1" title="Aero hinge moment per flap from the lifting line ({HINGE_TORQUES}).">τ hinge</th>
                </tr>
            </thead>
            <tbody>
                {#each positions as [name, rad] (name)}
                    {@const torque = hingeByName.get(name)}
                    <tr class="border-b border-slate-200">
                        <td class="py-1 pr-2 text-slate-800 truncate" title={name}>{name}</td>
                        <td class="text-right py-1 px-1 font-mono tabular-nums">{fmt((rad * 180) / Math.PI, 1)}°</td>
                        <td class="text-right py-1 pl-1 font-mono tabular-nums">
                            {#if torque !== undefined}
                                {fmt(torque, 3)}
                            {:else}
                                <span class="text-slate-500">—</span>
                            {/if}
                        </td>
                    </tr>
                {/each}
            </tbody>
        </table>
        <div class="text-[10px] text-slate-600 leading-snug">
            <span class="text-slate-600">δ</span> measured joint position (/joint_states), degrees.
            <span class="text-slate-600 ml-2">τ hinge</span> aero hinge moment per flap
            ({hinge?.unit || 'N·m'}, {HINGE_TORQUES}).
        </div>
    {/if}
</div>
