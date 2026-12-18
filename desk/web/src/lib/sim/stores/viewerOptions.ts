// Viewer display toggles — keyboard-driven booleans / cycle-state for
// things that are noisy/redundant for some workflows (force arrows,
// per-panel overlay, …). Centralised store so the state is keybind-
// driven, persists across re-renders, and any HUD component can read
// the current value to mirror it back to the user.

import { writable } from 'svelte/store';
import { auxOutputsTracker } from './auxOutputsTracker';
import { nextCameraMode, type CameraMode } from '$lib/sim/cameraFollow';

/** null = overlay off; string = aux_outputs key (e.g. "lifting_system/gamma"). */
export type OverlaySignal = string | null;
/** The strut band's grid: the quality's default, or 1024² / 2048² (2 cm cells). */
export type StrutGrid = 'auto' | 1024 | 2048;

export interface ViewerOptions {
    /** Show per-surface force arrows. Default off — they're loud at trim. */
    showArrows: boolean;
    /** The lifting line's vortex system (/fcs/vortices, subscribed only while shown). Toggle with B. */
    showVortices: boolean;
    /** The vortices raw per horseshoe, instead of coincident segments summed (the net strength). */
    vortexRaw: boolean;
    /** A fixed colour range for Γ (m²/s), or null: from each frame's max |Γ|. Session only. */
    vortexFixedRange: number | null;
    /**
     * Active per_panel / per_flap overlay selection. `null` hides the overlay;
     * otherwise the value is an aux_outputs key such as
     * `"lifting_system/gamma"` matching an `AuxOutputSample` in
     * `auxOutputsTracker`.
     */
    overlaySignal: OverlaySignal;
    /** Key / camera help popover under the toolbar. Toggle with H or ?. */
    helpOpen: boolean;
    /** The simulator's sea alone: the wake's heights hidden (its slopes kept). Toggle with X. */
    exactSurface: boolean;
    /** The trail layer on the water (foam, bubbles, the furrow): off to check the other layers. Session only. */
    showTrail: boolean;
    /** The strut band's grid (Graphics panel). Session only. */
    strutGrid: StrutGrid;
    /** The camera: free (its world direction), follow (its place relative to the vessel as it turns), on
     *  board (a first-person view pitching and rolling with the vessel). Cycle with C. */
    cameraMode: CameraMode;
}

const INITIAL: ViewerOptions = {
    showArrows: false,
    showVortices: false,
    vortexRaw: false,
    vortexFixedRange: null,
    overlaySignal: null,
    helpOpen: false,
    exactSurface: false,
    showTrail: true,
    strutGrid: 'auto',
    cameraMode: 'free',
};

function createViewerOptions() {
    const { subscribe, update } = writable<ViewerOptions>({ ...INITIAL });
    let cancelOverlayProbe: (() => void) | null = null;

    /** Signals the panel paint can show: per-panel, then per-flap. */
    function paintable(): string[] {
        return [...auxOutputsTracker.getAvailable('per_panel'), ...auxOutputsTracker.getAvailable('per_flap')];
    }

    function toggleArrows() {
        update((s) => ({ ...s, showArrows: !s.showArrows }));
    }

    function toggleVortices() {
        update((s) => ({ ...s, showVortices: !s.showVortices }));
    }

    function toggleVortexRaw() {
        update((s) => ({ ...s, vortexRaw: !s.vortexRaw }));
    }

    /** A positive fixed range, or null for automatic (anything else ignored). */
    function setVortexFixedRange(range: number | null) {
        if (range !== null && !(range > 0 && Number.isFinite(range))) return;
        update((s) => ({ ...s, vortexFixedRange: range }));
    }

    /** G-key cycle. Derives the list from the tracker (per_panel, then
     *  per_flap). New signals on the sandbox appear in the cycle
     *  automatically — no hardcoded list. */
    function cycleOverlay() {
        const available = paintable();
        if (available.length === 0) {
            probeForFirstOverlay();
            return;
        }
        update((s) => {
            const cycle: OverlaySignal[] = [null, ...available];
            const idx = cycle.indexOf(s.overlaySignal);
            const next = cycle[(idx + 1) % cycle.length];
            return { ...s, overlaySignal: next };
        });
    }

    /** Briefly subscribe when G is pressed before the Plant tab has
     *  discovered any aux channels. Selecting the first per-panel or
     *  per-flap sample activates the normal overlay consumer; no
     *  diagnostic subscription is left running when no such sample
     *  arrives. */
    function probeForFirstOverlay() {
        if (cancelOverlayProbe !== null) return;
        const release = auxOutputsTracker.acquire();
        let unsubscribe = () => {};
        let timeout: ReturnType<typeof setTimeout> | null = null;
        let finished = false;

        const finish = () => {
            if (finished) return;
            finished = true;
            unsubscribe();
            if (timeout !== null) clearTimeout(timeout);
            release();
            cancelOverlayProbe = null;
        };
        cancelOverlayProbe = finish;
        unsubscribe = auxOutputsTracker.subscribe(() => {
            const discovered = paintable();
            if (discovered.length === 0) return;
            update((s) => ({ ...s, overlaySignal: discovered[0] }));
            queueMicrotask(finish);
        });
        timeout = setTimeout(finish, 1000);
    }


    function toggleTrail() {
        update((s) => ({ ...s, showTrail: !s.showTrail }));
    }

    function setStrutGrid(strutGrid: StrutGrid) {
        update((s) => ({ ...s, strutGrid }));
    }

    function toggleHelp() {
        update((s) => ({ ...s, helpOpen: !s.helpOpen }));
    }

    function toggleExactSurface() {
        update((s) => ({ ...s, exactSurface: !s.exactSurface }));
    }

    function cycleCamera() {
        update((s) => ({ ...s, cameraMode: nextCameraMode(s.cameraMode) }));
    }

    return {
        subscribe,
        toggleArrows,
        toggleVortices,
        toggleVortexRaw,
        setVortexFixedRange,
        cycleOverlay,
        toggleHelp,
        toggleExactSurface,
        cycleCamera,
        toggleTrail,
        setStrutGrid,
    };
}

export const viewerOptions = createViewerOptions();
