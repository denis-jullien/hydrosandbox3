// The trail's sources (pure): the struts' furrow and bubble line, hull wash, breaking, landings,
// the run-up hump; the window and its precise lookups.
import { BREAK_RATE, BUBBLE_PER_KG, BUBBLE_STREAK, FOLD_BREAK, LANDING_B_MAX, MAX_STRUT_STAMPS, RIPPLE_PER_KG, TAU_B, TRAIL_AHEAD } from './params';

export const furrowWidth = (t: number, U: number): number => Math.min(0.5, Math.max(0.2, 0.2 + (2 * t * Math.max(U, 0)) / 5));
export const furrowStrength = (U: number): number => Math.min(1, Math.max(U, 0) / 4);
export const bubbleWidth = (t: number): number => t + 0.03;
export const bubbleStamp = (U: number): number => BUBBLE_STREAK * furrowStrength(U);
/** How far behind a part at speed U (m/s) its bubbles stay above `level`. */
export const streakLength = (U: number, level: number): number => {
    const s = bubbleStamp(U);
    return s <= level ? 0 : U * TAU_B * Math.log(s / level);
};
export const washStrength = (U: number): number => Math.min(1, Math.max(U, 0) / 3);
export const breakingRate = (fold: number): number => BREAK_RATE * Math.max(0, fold - FOLD_BREAK);
/** Which wake band's fold breaks into foam: the broad band's gravity waves (a hull-borne bow wave, steep
 *  wake crests); the strut band's 2 cm field folds under the spray's splash rings, which are not
 *  breaking crests (spray leaves no lasting white). */
export const breaksFrom = (split: 'broad' | 'strut'): boolean => split === 'broad';
/** One landing of mass m (kg) in a cell of size dx (m): bubbles (gone in about a second) and ripple
 *  intensity — no foam: spray leaves no lasting white. */
export const landingDeposits = (m: number, dx: number): { bubbles: number; ripple: number } => ({
    bubbles: (BUBBLE_PER_KG * m) / (dx * dx),
    ripple: (RIPPLE_PER_KG * m) / (dx * dx),
});
/** The bubbles after a landing deposit: raised at most to LANDING_B_MAX, a higher streak kept. */
export const landedBubbles = (B: number, landed: number): number => Math.max(B, Math.min(B + landed, LANDING_B_MAX));
export const runupHeight = (U: number, chord: number): number => Math.min((U * U) / (2 * 9.81), 0.5 * chord);

export interface TrailSpec { n: number; dx: number; furrow: boolean }
/** The window's cell-0 corner (integer cells): the boat TRAIL_AHEAD of the box from its forward edge. */
export function trailOrigin(bx: number, bz: number, fx: number, fz: number, spec: TrailSpec): [number, number] {
    const back = (0.5 - TRAIL_AHEAD) * spec.n * spec.dx;
    return [Math.floor((bx - fx * back) / spec.dx) - spec.n / 2, Math.floor((bz - fz * back) / spec.dx) - spec.n / 2];
}
/** A world point modulo the texture's period (f64): the fine tile samples uv = (local + this) / L. */
export function fineTrailOffset(x: number, z: number, spec: TrailSpec): [number, number] {
    const L = spec.n * spec.dx;
    return [Math.fround(x - Math.floor(x / L) * L), Math.fround(z - Math.floor(z / L) * L)];
}

export interface StrutStamp {
    point: { x: number; z: number }; prev: { x: number; z: number }; chordDir: { x: number; z: number };
    chord: number; thickness: number; flowSpeed: number;
}
/** ≤ 8 struts, window-relative (origin in metres, f64): trailing-edge segment, then σ_T, s_T, σ_B, s_B. */
export function packStruts(struts: readonly StrutStamp[], originM: [number, number], out: Float32Array): number {
    const n = Math.min(struts.length, MAX_STRUT_STAMPS);
    for (let j = 0; j < n; j++) {
        const s = struts[j], h = s.chord / 2, o = 8 * j;
        out[o] = s.prev.x + s.chordDir.x * h - originM[0]; out[o + 1] = s.prev.z + s.chordDir.z * h - originM[1];
        out[o + 2] = s.point.x + s.chordDir.x * h - originM[0]; out[o + 3] = s.point.z + s.chordDir.z * h - originM[1];
        out[o + 4] = furrowWidth(s.thickness, s.flowSpeed) / 4; out[o + 5] = furrowStrength(s.flowSpeed);
        out[o + 6] = bubbleWidth(s.thickness) / 4; out[o + 7] = bubbleStamp(s.flowSpeed);
    }
    return n;
}

export const trailResumed = (prev: number, level: number): boolean => prev <= 0 && level > 0;
