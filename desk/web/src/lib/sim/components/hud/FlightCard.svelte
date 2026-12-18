<!--
  FlightCard — top-left HUD: h, θ, φ, |v|, ψ rate as `actual → target`. Actuals
  from /tf (height) and the VN-300 of /fcs/sensors/<name> (attitude, speed, yaw rate), in each row's
  unit; targets are the controller setpoints of the same key, in the unit their
  descriptors declare (radians shown as degrees: params/units), shown only when
  that is the row's unit. A row turns
  amber when it is off target beyond flight.ts TOLERANCE. Render timing in
  a dim footer. Every value has a fixed width in `ch` (monospace), so the card
  keeps its size as the numbers change. Manual input is armed from its header
  chip (also M / gamepad Start; the card green while armed, its targets the
  manual speed / turn); the key / button legend is in the help (H / ?).
-->
<script lang="ts">
    import { Card, CardContent } from '$lib/components/ui/card';
    import { poseTracker, renderTiming } from '$lib/sim/stores/poseTracker';
    import { vn300 } from '$lib/vessel/vn300';
    import { quaternionToEuler } from '$lib/types';
    import { setpointsByKey } from '$lib/vessel/controllerParams';
    import { displayUnit } from '$lib/params/units';
    import { offTarget, yawRate } from '$lib/vessel/flight';
    import { manualInput } from '$lib/vessel/manualInput';
    import { Gamepad2 } from '@lucide/svelte';

    const DEG = 180 / Math.PI;
    // Each row's unit: the unit its actual is computed in here.
    const ROWS = [
        { key: 'height',    label: 'h',  digits: 3, unit: 'm' },
        { key: 'pitch',     label: 'θ',  digits: 1, unit: '°' },
        { key: 'roll',      label: 'φ',  digits: 1, unit: '°' },
        { key: 'speed',     label: 'v',  digits: 2, unit: 'm/s' },
        { key: 'turn_rate', label: 'ψ rate', digits: 1, unit: '°/s' },   // not ψ̇: the monospace font drops the dot
    ];

    const attitude = $derived($vn300 ? quaternionToEuler($vn300.quaternion) : null);   // NED, degrees
    const actual = $derived<Record<string, number | undefined>>({
        height: $poseTracker.buffer.at(-1)?.positionThree.y,
        pitch: attitude?.pitch,
        roll: attitude?.roll,
        speed: $vn300 ? Math.hypot(...$vn300.velNed) : undefined,
        turn_rate: $vn300 && attitude
            ? yawRate($vn300.omega, attitude.roll / DEG, attitude.pitch / DEG) * DEG
            : undefined,
    });

    /** The setpoint in the row's unit, or undefined (none, or declared in another unit / none). */
    function target(row: (typeof ROWS)[number]): number | undefined {
        const s = $setpointsByKey.get(row.key);
        if (!s) return undefined;
        const shown = displayUnit(s.unit);
        return shown.unit === row.unit ? s.value / shown.scale : undefined;
    }

    function fmt(v: number | undefined | null, digits: number): string {
        return v === undefined || v === null || !Number.isFinite(v) ? '—' : v.toFixed(digits);
    }
</script>

<Card class="py-0 gap-0 bg-slate-900/80 backdrop-blur-sm text-slate-100 font-mono {$manualInput.armed ? 'border-emerald-400' : 'border-slate-700'}">
    <CardContent class="p-3 text-xs min-w-[220px]">
        <div class="mb-1.5 flex items-center gap-2">
            <span class="flex-1 text-[10px] uppercase tracking-wider text-slate-400">Flight</span>
            <button type="button" aria-label="Manual input" aria-pressed={$manualInput.armed} onclick={manualInput.toggleArm}
                title="{$manualInput.armed ? 'Disarm' : 'Arm'} manual input (M, gamepad Start) — gamepad: {$manualInput.source ?? 'none, press a button on it'}"
                class="flex h-7 items-center gap-1.5 rounded-md border px-2 text-[10px] font-semibold uppercase tracking-wider
                    {$manualInput.armed ? 'border-emerald-400 bg-emerald-500/25 text-emerald-200' : 'border-slate-600 text-slate-300 hover:bg-slate-800'}">
                <Gamepad2 class="h-3.5 w-3.5 {$manualInput.source ? '' : 'opacity-40'}" />
                {$manualInput.armed ? 'Armed' : 'Manual'}
                <span class="h-2 w-2 rounded-full {$manualInput.armed ? 'bg-emerald-400' : 'border border-slate-400'}"></span>
            </button>
        </div>
        {#if $manualInput.refused && !$manualInput.armed}
            <div class="mb-1.5 text-[10px] text-amber-300">No speed setpoint yet — waiting for the controller.</div>
        {/if}
        <div class="grid grid-cols-[auto_auto_auto_auto] gap-x-2 gap-y-0.5 items-baseline">
            {#each ROWS as row (row.key)}
                {@const a = actual[row.key]}
                {@const t = target(row)}
                <span class="text-slate-400">{row.label}</span>
                <span class="w-[8ch] text-right tabular-nums text-sm {offTarget(row.key, a, t) ? 'text-amber-300' : 'text-slate-50'}">
                    {fmt(a, row.digits)}
                </span>
                <span class="w-[9ch] text-right tabular-nums text-slate-500">
                    {#if t !== undefined}→ {fmt(t, row.digits)}{/if}
                </span>
                <span class="w-[3ch] text-slate-500 text-[10px]">{row.unit}</span>
            {/each}
        </div>
        <div class="mt-2 pt-1.5 border-t border-slate-700/70 text-[10px] text-slate-500 tabular-nums whitespace-nowrap">
            <span class="inline-block w-[5ch] text-right">{fmt($renderTiming.frameTimeMs, 1)}</span> ms frame · Δ
            <span class="inline-block w-[4ch] text-right">{fmt($renderTiming.offsetToLatestMs, 0)}</span> ms · t
            <span class="inline-block w-[7ch] text-right">{fmt($renderTiming.renderSimT, 1)}</span> s · sim
            <!-- The sim's real-time factor: amber when it runs slow (the scene in slow motion is the sim's pace). -->
            <span class="inline-block w-[4ch] text-right {($renderTiming.simRate ?? 1) < 0.9 ? 'text-amber-300' : ''}">{fmt($renderTiming.simRate, 2)}</span>×
        </div>
    </CardContent>
</Card>
