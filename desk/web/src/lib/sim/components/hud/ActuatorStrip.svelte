<!--
  ActuatorStrip — bottom-left HUD. One bar per joint or flap centred at 0
  (full scale ±20°): fill = position of the plant (/joint_states, by thing),
  amber tick = the command of its control (/fcs/actuators/command, paired by
  thing through the controls of /fcs/scene). One bar per propeller, fill =
  shaft speed of the plant (/fcs/actuators/state), amber tick = its command,
  full scale = max seen (≥ 60 rev/s).
-->
<script lang="ts">
    import { Card, CardContent } from '$lib/components/ui/card';
    import { servoTracker } from '$lib/sim/stores/servoTracker';
    import { actuators } from '$lib/vessel/actuatorCommands';

    const SERVO_FULL_SCALE_DEG = 20;
    const PROP_MIN_FULL_SCALE = 60;
    const DEG = 180 / Math.PI;

    const servos = $derived(
        [...$servoTracker.positions].map(([name, rad]) => ({
            name,
            actual: rad * DEG,
            cmd: ($actuators.get(name)?.command ?? Number.NaN) * DEG,
        })),
    );
    const props = $derived([...$actuators.values()].filter((a) => a.kind === 'shaft_speed_revps'));
    let maxSeen = PROP_MIN_FULL_SCALE;
    const propScale = $derived.by(() => {
        for (const p of props) for (const v of [p.state, p.command]) if (Number.isFinite(v)) maxSeen = Math.max(maxSeen, Math.abs(v));
        return maxSeen;
    });

    /** −50..50 (% of bar width from the centre). */
    const pct = (v: number, full: number) => Math.max(-1, Math.min(1, v / full)) * 50;
    const fmt = (v: number, digits = 1) => (Number.isFinite(v) ? v.toFixed(digits) : '—');
</script>

{#if servos.length > 0 || props.length > 0}
    <Card class="py-0 gap-0 bg-slate-900/80 backdrop-blur-sm text-slate-100 border-slate-700 font-mono">
        <CardContent class="p-3 text-[11px] w-[340px] space-y-1">
            <div class="text-[10px] uppercase tracking-wider text-slate-400 mb-1">Actuators</div>
            {#each servos as s (s.name)}
                {@const p = pct(s.actual, SERVO_FULL_SCALE_DEG)}
                <div class="grid grid-cols-[4.5rem_1fr_4rem] items-center gap-2">
                    <span class="text-slate-400 truncate" title={s.name}>{s.name}</span>
                    <div class="relative h-2 rounded-full bg-slate-700/60">
                        <div class="absolute inset-y-0 left-1/2 w-px bg-slate-500"></div>
                        <div
                            class="absolute inset-y-0 rounded-full bg-sky-400"
                            style="left: {50 + Math.min(0, p)}%; width: {Math.abs(p)}%"
                        ></div>
                        {#if Number.isFinite(s.cmd)}
                            <div
                                class="absolute -inset-y-0.5 w-0.5 -translate-x-1/2 bg-amber-300"
                                style="left: {50 + pct(s.cmd, SERVO_FULL_SCALE_DEG)}%"
                                title="cmd {fmt(s.cmd)}°"
                            ></div>
                        {/if}
                    </div>
                    <span class="text-right tabular-nums">{fmt(s.actual)}°</span>
                </div>
            {/each}
            {#each props as p, i (p.thing)}
                <div class="grid grid-cols-[4.5rem_1fr_4rem] items-center gap-2 {i === 0 ? 'pt-1.5' : ''}">
                    <span class="text-slate-400 truncate" title={p.thing}>{p.thing}</span>
                    <div class="relative h-2 rounded-full bg-slate-700/60">
                        {#if Number.isFinite(p.state)}
                            <div
                                class="absolute inset-y-0 left-0 rounded-full bg-emerald-400"
                                style="width: {Math.min(100, (Math.abs(p.state) / propScale) * 100)}%"
                            ></div>
                        {/if}
                        {#if Number.isFinite(p.command)}
                            <div
                                class="absolute -inset-y-0.5 w-0.5 -translate-x-1/2 bg-amber-300"
                                style="left: {Math.min(100, (Math.abs(p.command) / propScale) * 100)}%"
                                title="cmd {fmt(p.command, 0)} rev/s"
                            ></div>
                        {/if}
                    </div>
                    <span class="text-right tabular-nums">{fmt(p.state, 0)} rev/s</span>
                </div>
            {/each}
        </CardContent>
    </Card>
{/if}
