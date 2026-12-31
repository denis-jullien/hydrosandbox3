<!--
  ViewerToolbar — top-right chips mirroring the viewer toggles (F arrows, B vortex wake,
  G overlay, X exact surface, C camera: free / follow / on board, V graphics settings, ? help);
  clickable, highlighted when on. A reset chip first while the bridge offers the
  plant's /fcs/plant/reset (one click; its reply shown on the chip), and beside it the start-air chip
  (StartAir) while it offers /fcs/plant/start_air and the failure chip (FailureChip) while it offers
  /fcs/plant/fail; below the chips, why there is no air (StartAirReason). The help popover lists the camera, layer and
  panel keys and the manual-input keyboard / gamepad legend.
-->
<script lang="ts">
    import { drawers } from '$lib/stores/drawers';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { simReset } from '$lib/sim/stores/simReset';
    import { vesselArrowScale } from '$lib/vessel/linkOverlays';
    import WingStripLoads from './WingStripLoads.svelte';
    import StartAir from './StartAir.svelte';
    import StartAirReason from './StartAirReason.svelte';
    import FailureChip from './FailureChip.svelte';

    let loadsOpen = $state(false);

    const PAINT_LABEL = { off: 'load paint', force: 'strip force', cl: 'strip lift coeff.', gamma: 'ring circulation' };

    function chip(on: boolean): string {
        return [
            'px-2 py-1 rounded-md border font-mono text-[11px] backdrop-blur-sm transition-colors',
            on
                ? 'bg-sky-500/25 border-sky-400/60 text-sky-50'
                : 'bg-slate-900/70 border-slate-700 text-slate-400 hover:text-slate-100',
        ].join(' ');
    }

    const RESET_LABEL = { idle: 'reset', pending: 'resetting…', done: 'reset ✓', failed: 'reset failed' } as const;
    const CAMERA_LABEL = { free: 'free', follow: 'follow', pov: 'on board' } as const;
    function resetChip(phase: keyof typeof RESET_LABEL): string {
        const tone = phase === 'done' ? 'bg-emerald-500/25 border-emerald-400/60 text-emerald-50'
            : phase === 'failed' ? 'bg-red-500/25 border-red-400/60 text-red-50'
            : phase === 'pending' ? 'bg-amber-500/25 border-amber-400/60 text-amber-50'
            : 'bg-slate-900/70 border-slate-700 text-slate-400 hover:text-slate-100';
        return `px-2 py-1 rounded-md border font-mono text-[11px] backdrop-blur-sm transition-colors ${tone}`;
    }

    const HELP: [string, [string, string][]][] = [
        ['Camera', [['drag', 'orbit'], ['wheel', 'zoom'], ['right-drag', 'pan'], ['C', 'free → follow the turns → on board']]],
        ['Layers', [['F', 'force arrows'], ['B', 'vortex wake (Γ)'], ['G', 'load paint: force, lift coefficient, circulation'], ['X', 'exact surface (no wake heights)']]],
        ['Panels', [['V', 'graphics settings']]],
        ['Manual input — keyboard', [['M', 'arm / disarm'], ['↑ ↓  W S', 'speed ± (hold = ramp)'], ['← →  Q E', 'turn (release = straight)'], ['Space', 'speed 0']]],
        ['Manual input — gamepad', [['Start', 'arm / disarm'], ['L-stick ↕  RT LT', 'speed ramp'], ['R-stick ↔', 'turn'], ['B', 'speed 0']]],
        ['', [['H / ?', 'this help']]],
    ];
</script>

<div class="flex flex-col items-end gap-2">
    <div class="flex gap-1.5">
        {#if $simReset.available}
            <button type="button" class={resetChip($simReset.phase)} onclick={simReset.reset} disabled={$simReset.phase === 'pending'}
                title={$simReset.message ? `Reset the plant (/fcs/plant/reset): ${$simReset.message}` : 'Reset the plant (/fcs/plant/reset)'}>
                {RESET_LABEL[$simReset.phase]}
            </button>
        {/if}
        <StartAir />
        <FailureChip />
        <button type="button" class={chip($viewerOptions.showArrows)} onclick={viewerOptions.toggleArrows}
            title="Force arrows: the water load of each foil and strut{$vesselArrowScale ? `, 1 m for ${$vesselArrowScale.newtonsPerMetre} N` : ''} (F)">
            <span class="text-slate-500">F</span> arrows
        </button>
        <button type="button" class={chip(loadsOpen)} onclick={() => loadsOpen = !loadsOpen} title="Elevator load envelope and fixed analysis export" aria-expanded={loadsOpen}>
            elevator loads
        </button>
        <button type="button" class={chip($viewerOptions.showVortices)} onclick={viewerOptions.toggleVortices}
            title="Vortex wake: the vortex rings of the foils and of their wake, coloured by the net Γ of each line (B)">
            <span class="text-slate-500">B</span> vortices
        </button>
        <button type="button" class={chip($viewerOptions.overlaySignal !== null)} onclick={viewerOptions.cycleOverlay} title="Load paint on the foils: off → force of each strip per metre of span → lift coefficient of each strip → circulation of each ring (G)">
            <span class="text-slate-500">G</span>
            <span class="inline-block max-w-[14rem] truncate align-bottom">{PAINT_LABEL[$viewerOptions.overlaySignal ?? 'off']}</span>
        </button>
        <button type="button" class={chip($viewerOptions.exactSurface)} onclick={viewerOptions.toggleExactSurface} title="Exact surface: the simulator's sea without the wake's heights (X)">
            <span class="text-slate-500">X</span> exact
        </button>
        <button type="button" class={chip($viewerOptions.cameraMode !== 'free')} onclick={viewerOptions.cycleCamera}
            title="Camera: free (its own direction) → follow (keeps its place relative to the vessel as it turns) → on board (first person, pitching and rolling with the vessel; the wheel zooms) (C)">
            <span class="text-slate-500">C</span> {CAMERA_LABEL[$viewerOptions.cameraMode]}
        </button>
        <button type="button" class={chip($drawers.open === 'graphics')} onclick={() => drawers.toggle('graphics')} title="Graphics settings: sky, water & effects, quality (V)">
            <span class="text-slate-500">V</span> graphics
        </button>
        <button type="button" class={chip($viewerOptions.helpOpen)} onclick={viewerOptions.toggleHelp} title="Help (H)" aria-label="Help">
            ?
        </button>
    </div>
    <StartAirReason />
    <WingStripLoads open={loadsOpen} />
    {#if $viewerOptions.helpOpen}
        <div class="w-80 rounded-md border border-slate-700 bg-slate-900/90 p-3 font-mono text-[11px] text-slate-200 backdrop-blur-sm space-y-2">
            {#each HELP as [title, rows] (title)}
                <div>
                    {#if title}<div class="text-[10px] uppercase tracking-wider text-slate-400 mb-0.5">{title}</div>{/if}
                    {#each rows as [k, what] (k)}
                        <div class="flex justify-between gap-3"><span class="text-slate-400">{k}</span><span>{what}</span></div>
                    {/each}
                </div>
            {/each}
        </div>
    {/if}
</div>
