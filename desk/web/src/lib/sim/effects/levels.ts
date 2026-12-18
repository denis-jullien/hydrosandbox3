// Effective levels: each effect × the master; visibility blends from the inspect value (σ × 0.3,
// the clearest) at master 0 to the clarity slider at master 1; the spray intensity × to 1 likewise.
import type { WaterEffectsState } from '$lib/sim/stores/waterEffects';

export const INSPECT_VISIBILITY = 3.3;

export function effectiveLevels(s: WaterEffectsState): { spray: number; foam: number; visibility: number; boost: number } {
    return {
        spray: s.master * s.spray,
        foam: s.master * s.foam,
        visibility: INSPECT_VISIBILITY + (s.clarity - INSPECT_VISIBILITY) * s.master,
        // The spray intensity ×, blending to 1 (physical) as the master drops.
        boost: 1 + (s.sprayBoost - 1) * s.master,
    };
}
