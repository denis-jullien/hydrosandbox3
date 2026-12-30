// Viewer display toggles — keyboard-driven booleans / cycle-state for
// things that are noisy/redundant for some workflows (force arrows,
// per-panel overlay, …). Centralised store so the state is keybind-
// driven, persists across re-renders, and any HUD component can read
// the current value to mirror it back to the user.

import { writable } from 'svelte/store';
import { nextCameraMode, type CameraMode } from '$lib/sim/cameraFollow';

/** The load painted on the foils (vessel/overlay.ts): off, the force of each strip per metre of span, its lift
 *  coefficient. */
export type OverlaySignal = null | 'force' | 'cl';
const OVERLAYS: OverlaySignal[] = [null, 'force', 'cl'];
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
    /** The load painted on the foils. Cycle with G. */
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

    /** Key G: off, the strip force, the strip lift coefficient. */
    function cycleOverlay() {
        update((s) => ({ ...s, overlaySignal: OVERLAYS[(OVERLAYS.indexOf(s.overlaySignal) + 1) % OVERLAYS.length] }));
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
