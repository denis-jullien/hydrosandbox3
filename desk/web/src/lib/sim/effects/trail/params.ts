// The wake trail & foam layer's constants (spec 2026-09-27-wake-trail-foam-design.md).
import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export const TRAIL_SPECS: Record<QualityLevel, { n: number; dx: number; furrow: boolean }> = {
    low: { n: 1024, dx: 0.15, furrow: false },
    medium: { n: 1024, dx: 0.075, furrow: true },
    high: { n: 1024, dx: 0.075, furrow: true },     // the 2048² at 5 cm cost ≈ 2 ms (bandwidth-bound): Medium's grid
};
/** The boat's place in the window: this fraction of it from the forward edge. */
export const TRAIL_AHEAD = 0.25;
export const TAU_T = 20;
/** The bubble streak's lifetime (s): at 6 m/s its bright core (B > 0.6) lasts ≈ 1.8 m, the visible
 *  streak (B > 0.25) ≈ 5 m (the photos: a short streak; the furrow carries the wake beyond). */
export const TAU_B = 0.6;
/** The streak's stamp strength (× furrowStrength(U)), the same for every emitter. */
export const BUBBLE_STREAK = 1;
export const TAU_R = 0.15;
export const TAU_FLOOR = 1e-3;
const smooth01 = (u: number) => { const t = Math.min(1, Math.max(0, u)); return t * t * (3 - 2 * t); };
/** Foam lifetime (s): dense crest foam (stage A) 2 s, the lace it leaves (stage B) 10 s. */
export const tauFoam = (f: number): number => 2 + 8 * (1 - smooth01((f - 0.1) / 0.5));
export const D_T = 0.01;
export const D_F = 0.004;
export const D_B = 0.002;
/** Poseidon's cap on the per-step tent blend. */
export const BLUR_W_MAX = 0.3;
/** Tent blend weight for a diffusion D (m²/s): the tent adds 0.5 texel² of variance per full blend. */
export const blurWeight = (D: number, dt: number, dx: number): number => Math.min((2 * D * dt) / (0.5 * dx * dx), BLUR_W_MAX);
export const F_MAX = 8;
/** Area compensation on injected foam (blurring keeps the white area, not only the integral). */
export const FOAM_GAIN = 1.3;
export const BUBBLE_PER_KG = 0.3;
/** The landings raise the bubbles at most to this, below the white core's 0.6: a landing patch is a
 *  light tint; the core stays the streak's alone. */
export const LANDING_B_MAX = 0.45;
export const RIPPLE_PER_KG = 9;
/** Atomic deposits hold amounts × 10⁶ as u32. */
export const DEPOSIT_SCALE = 1e-6;
export const FOLD_BREAK = 0.3;
export const BREAK_RATE = 5;
export const WASH_RATE = 2;
export const FURROW_DEPTH = 0.03;
export const TILT_T = 0.15;
export const EDGE_FADE = 0.08;
/** The foam level the render starts to draw white at (the area test's threshold). */
export const RENDER_FOAM = 0.3;
export const MAX_STRUT_STAMPS = 8;
