<script lang="ts">
    import { onMount } from 'svelte';
    import { stripLoadsTracker, loadFramePreview } from '$lib/sim/stores/stripLoadsTracker';
    import { DEFAULT_CALIBRATION, type StripRow, type Vec } from '$lib/sim/stripLoads';
    import { elevatorRows, elevatorAnalysisFiles, zipTextFiles } from '$lib/sim/elevatorAnalysis';

    let { open = false }: { open?: boolean } = $props();
    let component = $state(2);
    let setupWing = $state('');
    let draft = $state<number[]>([0, 0, 0, 0, 0, 0]);
    let exportError = $state('');
    const snapshot = $derived($stripLoadsTracker.wing);
    const panels = $derived(elevatorRows(snapshot));
    const selectedWing = $derived(panels.some((p) => p.link === setupWing) ? setupWing
        : panels.find((p) => p.label === 'Centre')?.link ?? panels[0]?.link ?? '');
    const calibration = $derived($stripLoadsTracker.calibrations[selectedWing] ?? DEFAULT_CALIBRATION);
    $effect(() => { draft = [...calibration.origin, ...calibration.rpy]; });
    $effect(() => { loadFramePreview.update((s) => ({ ...s, wing: selectedWing })); });
    const numbers = $derived(panels.flatMap((p) => p.rows.flatMap((r) => [r.min[component], r.max[component]])
        .map((v, i) => v/(p.rows[Math.floor(i/2)].end-p.rows[Math.floor(i/2)].start))).filter(Number.isFinite));
    const low = $derived(Math.min(0, ...numbers));
    const high = $derived(Math.max(0, ...numbers));
    const padding = $derived((high-low)*0.06 || 1);
    const sy = (v: number) => 164-(v-low+padding)/(high-low+2*padding)*142;
    const sx = (s: number, rows: StripRow[]) => 44+s/Math.max(1e-9, ...rows.map((r) => r.end))*256;
    const density = (r: StripRow, stat: 'current' | 'min' | 'max') => r[stat][component]/(r.end-r.start);
    const points = (rows: StripRow[], stat: 'current' | 'min' | 'max') => rows.map((r) => `${sx((r.start+r.end)/2, rows)},${sy(density(r, stat))}`).join(' ');
    const band = (rows: StripRow[]) => `${points(rows, 'max')} ${[...rows].reverse().map((r) => `${sx((r.start+r.end)/2, rows)},${sy(density(r, 'min'))}`).join(' ')}`;
    const fmt = (v: number, digits = 1) => Number.isFinite(v) ? v.toLocaleString(undefined, { maximumFractionDigits: digits }) : '—';
    const label = $derived(['Fx', 'Fy', 'Fz', '|F|'][component]);
    function total(rows: StripRow[]): number {
        const force = [0, 1, 2].map((c) => rows.reduce((sum, r) => sum+r.current[c], 0));
        return component === 3 ? Math.hypot(...force) : force[component];
    }
    onMount(() => stripLoadsTracker.acquire());

    function download() {
        exportError = '';
        try {
            const archive = zipTextFiles(elevatorAnalysisFiles(stripLoadsTracker.envelope('wing'), $stripLoadsTracker.rejected));
            const url = URL.createObjectURL(new Blob([archive], { type: 'application/zip' }));
            const a = document.createElement('a');
            a.href = url;
            a.download = 'elevator-analysis.zip';
            a.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch (error) { exportError = error instanceof Error ? error.message : 'Could not build the analysis export.'; }
    }
</script>

{#if open}
    <section aria-label="Elevator load envelope" class="w-[68rem] max-w-full max-h-[calc(100vh-7rem)] overflow-y-auto rounded-lg border border-slate-700 bg-slate-900/95 p-4 text-xs text-slate-200 shadow-xl backdrop-blur-sm">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div><strong class="text-sm">Elevator load envelope</strong><p class="mt-0.5 text-[11px] text-slate-400">Each elevator in its wing/CAD frame</p></div>
            <div class="flex gap-2">
                <button type="button" onclick={stripLoadsTracker.reset} class="rounded border border-slate-600 px-3 py-1.5">Reset envelope</button>
                <button type="button" onclick={download} disabled={!panels.length} class="rounded border border-sky-500 bg-sky-500/15 px-3 py-1.5 disabled:opacity-40">Export analysis</button>
            </div>
        </div>
        {#if exportError}<p role="alert" class="mb-2 text-red-300">{exportError}</p>{/if}
        <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex items-center gap-1" role="group" aria-label="Force component">
                {#each ['Fx', 'Fy', 'Fz', '|F|'] as name, i}<button type="button" aria-pressed={component === i} onclick={() => component = i} class="rounded border px-3 py-1 {component === i ? 'border-sky-400 bg-sky-500/20 text-sky-100' : 'border-slate-700 text-slate-400'}">{name}</button>{/each}
                <span class="ml-2 text-[11px] text-slate-400">N/m · force per metre</span>
            </div>
            <div class="text-[11px] text-slate-400"><span class="text-sky-300">■ min/max band</span><span class="ml-3 text-amber-400">● current sample</span></div>
        </div>
        {#if panels.length}
            <div class="mt-3 grid grid-cols-[repeat(auto-fill,minmax(17rem,1fr))] gap-3">
                {#each panels as panel (panel.link)}
                    <figure class="rounded border border-slate-700 bg-slate-950/30 p-2" aria-label="{panel.label} elevator loads">
                        <figcaption class="flex justify-between px-1"><strong>{panel.label}</strong><span class="text-[10px] text-slate-400">Current {component === 3 ? 'resultant' : label}: {fmt(total(panel.rows))} N</span></figcaption>
                        <svg viewBox="0 0 320 206" role="img" aria-label="{panel.label} minimum, maximum and current {label} force per metre" class="mt-1 w-full">
                            <line x1="44" x2="300" y1={sy(0)} y2={sy(0)} stroke="#64748b" />
                            <text x="39" y="25" text-anchor="end" fill="#94a3b8" font-size="9">{fmt(high)}</text>
                            <text x="39" y="164" text-anchor="end" fill="#94a3b8" font-size="9">{fmt(low)}</text>
                            <polygon points={band(panel.rows)} fill="#38bdf8" fill-opacity="0.17" />
                            <polyline points={points(panel.rows, 'min')} fill="none" stroke="#7dd3fc" stroke-opacity="0.65" stroke-width="1" />
                            <polyline points={points(panel.rows, 'max')} fill="none" stroke="#7dd3fc" stroke-opacity="0.65" stroke-width="1" />
                            <polyline points={points(panel.rows, 'current')} fill="none" stroke="#fbbf24" stroke-width="2" />
                            {#each panel.rows as row (row.id)}
                                <circle cx={sx((row.start+row.end)/2, panel.rows)} cy={sy(density(row, 'current'))} r="2.4" fill="#fbbf24"><title>Strip {row.strip} · {fmt((row.start+row.end)*500)} mm · current {fmt(density(row, 'current'))} N/m · min {fmt(density(row, 'min'))} · max {fmt(density(row, 'max'))}</title></circle>
                            {/each}
                            <text x="44" y="182" fill="#94a3b8" font-size="9">0</text>
                            <text x="300" y="182" text-anchor="end" fill="#94a3b8" font-size="9">{fmt(Math.max(...panel.rows.map((r) => r.end))*1000)} mm</text>
                            <text x="172" y="199" text-anchor="middle" fill="#94a3b8" font-size="9">Local quarter-chord station</text>
                        </svg>
                    </figure>
                {/each}
            </div>
            <p class="mt-2 text-[10px] text-slate-400">The plots share a vertical scale. The band combines extrema from different times; the orange curves belong to the same current sample.</p>
            <div class="mt-2 flex flex-wrap justify-between gap-2 text-[11px] text-slate-400"><span>{snapshot.count} samples · {fmt(snapshot.first ?? NaN, 2)}–{fmt(snapshot.last ?? NaN, 2)} s</span><span>{$stripLoadsTracker.rejected} incomplete/invalid samples skipped</span></div>
            <details class="mt-3 rounded border border-slate-700 p-2">
                <summary class="cursor-pointer text-slate-300">Strip values · {label} in N/m</summary>
                <div class="mt-2 grid grid-cols-[repeat(auto-fill,minmax(17rem,1fr))] gap-4">
                    {#each panels as panel (panel.link)}<div><strong>{panel.label}</strong><table class="mt-1 w-full text-right font-mono text-[10px] tabular-nums"><thead class="text-slate-400"><tr><th class="text-left">Strip</th><th>mm</th><th>Now</th><th>Min</th><th>Max</th></tr></thead><tbody>{#each panel.rows as row (row.id)}<tr class="border-t border-slate-800"><td class="py-1 text-left">{row.strip}</td><td>{fmt((row.start+row.end)*500)}</td><td>{fmt(density(row, 'current'))}</td><td>{fmt(density(row, 'min'))}</td><td>{fmt(density(row, 'max'))}</td></tr>{/each}</tbody></table></div>{/each}
                </div>
            </details>
            <details class="mt-2 rounded border border-slate-700 p-2">
                <summary class="cursor-pointer text-slate-300">CAD datum setup</summary>
                <div class="my-2 flex flex-wrap items-center gap-3"><label>Section <select aria-label="CAD datum section" value={selectedWing} onchange={(e) => setupWing = e.currentTarget.value} class="ml-1 rounded bg-slate-800 p-1">{#each panels as panel}<option value={panel.link}>{panel.label}</option>{/each}</select></label><label><input type="checkbox" checked={$loadFramePreview.show} onchange={(e) => loadFramePreview.update((s) => ({ ...s, show: e.currentTarget.checked }))} /> Show selected datum in 3D</label><span class="text-[10px] text-slate-400">X red · Y green · Z blue</span></div>
                <p class="mb-2 text-[10px] text-slate-400">Default origin: first quarter-chord station, not necessarily the attachment. Default axes: forward/starboard/down at zero articulation. CAD origin below is in that default frame; orientation is Rz(yaw) · Ry(pitch) · Rx(roll).</p>
                <div class="grid grid-cols-3 gap-2 md:grid-cols-6">{#each ['Origin X (m)', 'Origin Y (m)', 'Origin Z (m)', 'Roll (°)', 'Pitch (°)', 'Yaw (°)'] as name, i}<label class="text-[10px]">{name}<input aria-label={name} type="number" step="any" bind:value={draft[i]} class="mt-1 block w-full rounded bg-slate-800 p-1" /></label>{/each}</div>
                <button type="button" disabled={draft.some((v) => !Number.isFinite(v))} onclick={() => stripLoadsTracker.setCalibration(selectedWing, { origin: draft.slice(0, 3) as Vec, rpy: draft.slice(3) as Vec })} class="mt-2 rounded border border-slate-600 px-2 py-1">Apply datum · restart recording</button>
            </details>
        {:else}
            <p class="my-5 text-slate-400">{snapshot.rows.length ? 'This vessel has no elevator surfaces.' : 'Waiting for elevator telemetry.'}</p>
        {/if}
        <p class="mt-3 text-[10px] text-slate-400">Export analysis always saves all elevator parts, all six load components, real strip widths, reference points, CAD transforms and min/max times in one ZIP. The displayed component does not change the export. Full precision and column descriptions are included for analysis and Quarto reporting.</p>
        <details class="mt-2 text-[10px] text-slate-400"><summary class="cursor-pointer">Recording and model limits</summary><p class="mt-1">Observed while this viewer is connected; resets on simulation restart, reconnect or datum change. Normally 20 Hz, so faster peaks may be missed. Lattice loads and section drag only; buoyancy, weight, structural inertia, junction drag and strut drag at the waterline are excluded. Forces act at the exported reference point with the exported residual moment. CAD datums are session-only and included in the archive.</p></details>
    </section>
{/if}
