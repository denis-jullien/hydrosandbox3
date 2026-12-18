<!--
  Sensors diagnostics tab — the VN-300 and each A121 radar of the plant
  (`/fcs/sensors/<name>`: Vn300Sample, RadarSample). VN-300 rates and
  accelerations are in body FSD case axes; velocity is NED. A radar row:
  its distance, the status of the sample and the health kind (reason).
-->
<script lang="ts">
    import { vn300 } from '$lib/vessel/vn300';
    import { SENSOR_STATUS, radarReadings } from '$lib/vessel/linkOverlays';

    const statusName = (code: number): string => SENSOR_STATUS[code] ?? String(code);

    const imu = $derived($vn300);

    function fmt(v: number | undefined, digits = 2, unit = ''): string {
        if (v === undefined || !Number.isFinite(v)) return '—';
        const s = v.toFixed(digits);
        return unit ? `${s} ${unit}` : s;
    }
</script>

<div class="text-xs font-sans space-y-4">
    <!-- IMU -->
    <section>
        <div class="text-[10px] uppercase tracking-wider text-slate-600 mb-1">VN-300 IMU</div>
        <div class="grid grid-cols-3 gap-x-3 gap-y-0.5 text-[11px]">
            <div></div>
            <div class="text-right text-slate-600">ω [rad/s]</div>
            <div class="text-right text-slate-600">a [m/s²]</div>
            {#each ['x', 'y', 'z'] as axis, i (axis)}
                <div class="text-slate-600">{axis}</div>
                <div class="text-right font-mono tabular-nums">{fmt(imu?.omega[i], 3)}</div>
                <div class="text-right font-mono tabular-nums">{fmt(imu?.accelBody[i], 3)}</div>
            {/each}
        </div>
        <div class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[11px] mt-1">
            <div class="text-slate-600">v NED</div>
            <div class="text-right font-mono tabular-nums">
                {fmt(imu?.velNed[0], 2)}, {fmt(imu?.velNed[1], 2)}, {fmt(imu?.velNed[2], 2)} m/s
            </div>
            <div class="text-slate-600">INS status</div>
            <div class="text-right font-mono tabular-nums">{imu ? `0x${imu.insStatus.toString(16).padStart(4, '0')}` : '—'}</div>
            <div class="text-slate-600">sample</div>
            <div class="text-right font-mono tabular-nums">{imu ? statusName(imu.status) + (imu.reason ? ` (${imu.reason})` : '') : '—'}</div>
        </div>
        <div class="text-[10px] text-slate-600 mt-1">
            body FSD (x forward, y starboard, z down); acceleration
            gravity-removed (VN-300).
        </div>
    </section>

    <!-- A121 ranges -->
    <section>
        <div class="text-[10px] uppercase tracking-wider text-slate-600 mb-1">A121 radars</div>
        <div class="grid grid-cols-3 gap-x-3 gap-y-0.5 text-[11px]">
            <div></div>
            <div class="text-right text-slate-600">distance [m]</div>
            <div class="text-right text-slate-600">sample</div>
            {#each [...$radarReadings] as [name, r] (name)}
                <div class="text-slate-600">{name}</div>
                <div class="text-right font-mono tabular-nums">{fmt(r.distance, 3)}</div>
                <div class="text-right font-mono tabular-nums text-slate-600" title={r.reason}>{statusName(r.status)}</div>
            {/each}
        </div>
    </section>
</div>
