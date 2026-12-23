// The spectral wake's constants (spec 2026-09-27-spectral-wake-design.md) and the helpers the CPU
// reference and the GPU band share.
export const G = 9.81;
export const RHO = 1000;
/** Surface tension (N/m): capillarity in the dispersion, ω² = (g·k + σ·k³/ρ)·tanh(k·d). */
export const SIGMA_TENSION = 0.072;
/** Damping γ(k) = GAMMA0 + GAMMA_HIGH·(k/k_max)⁴ (s⁻¹): transients die, grid noise within a second. */
export const GAMMA0 = 0.02;
export const GAMMA_HIGH = 2;
/** Band split: the broad band keeps k < SPLIT_K0, the strut band k > SPLIT_K1 (rad/m), smooth between. */
export const SPLIT_K0 = 1.6;
export const SPLIT_K1 = 2.4;
export const SPONGE_EVERY = 3;
export const SPONGE_RING = 0.1;
export const SPONGE_BETA = 0.25;
/** Per-band sponge strength: a moving box crosses its ring in a fraction of a second (the strut band's
 *  1.5–2 m ring at cruise speed; the broad band's 25.6 m ring while a turn re-centres it). */
export const SPONGE_BETA_BROAD = 0.25;
export const SPONGE_BETA_STRUT = 2.5;
/** The sponge once per frame: β per SPONGE_EVERY substeps, scaled to the frame's substeps (mask^{n/3}). */
export const spongeBetaPerFrame = (beta: number, substeps: number): number => (beta * substeps) / SPONGE_EVERY;
/** The forcing loop stops at the first element (sorted by depth) with k·h above this: e^{−k·h} < 10⁻⁴. */
export const CULL_KH = 9.2;
/** The POC has 82 strips, and each surface-piercing part adds 8 elements. */
export const MAX_ELEMENTS = 256;
/** The forcing floor (m) without a strut band (Low); with one, the strut band's cell (band.ts sigmaFloor).
 *  Applied once before banding: both bands must see the same σ. */
export const SIGMA_MIN = 0.06;
/** A substep advances the elements by at most this (m) — or half the band's cell, if larger. */
export const SUBSTEP_LENGTH = 0.03;
export const FORCE_STALE_S = 0.5;
export const MAX_SUBSTEPS = 4;

export type Split = 'none' | 'broad' | 'strut';

/** A forcing element relative to a band's origin: position (m), depth h ≥ 0, footprint σ, pressure
 *  load sP (N) and volume flux sQ (m³/s). */
export interface BandElement { rx: number; rz: number; h: number; sigma: number; sP: number; sQ: number }

/** Partition of unity in k: broad + strut = 1 everywhere (smoothstep between the split wavenumbers). */
export function splitWeights(k: number): { broad: number; strut: number } {
    const t = Math.min(Math.max((k - SPLIT_K0) / (SPLIT_K1 - SPLIT_K0), 0), 1);
    const strut = t * t * (3 - 2 * t);
    return { broad: 1 - strut, strut };
}

/** Sponge factor at box fraction u (0…1 along one axis): 1 inside, e^{−β} at the edge. */
export function spongeMask(u: number, beta: number, ring: number): number {
    const d = Math.min(u, 1 - u);
    const s = Math.max(0, 1 - d / ring);
    return Math.exp(-beta * s * s);
}
