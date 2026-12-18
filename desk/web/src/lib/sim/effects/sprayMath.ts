// Strut spray rates (Chapman 1971, NUC TP 251: ṁ = C_M·ρ·U·t², C_M ≈ 0.37·(t/c)·Fr_c, a scaling
// law refitted from the tabulated data), ramped in over chord Froude 1–3 (a strut sprays only above
// it); the fluid's particle budgets by quality.
import type { QualityLevel } from '$lib/sim/stores/renderQuality';

const G = 9.81, RHO = 1000;
/** Fluid particles by quality (none on Low). */
export const SPRAY_BUDGET: Record<QualityLevel, number> = { low: 0, medium: 16384, high: 65536 };
export const MAX_EMITTERS = 8;

export function froudeRamp(frc: number): number {
    const x = Math.min(1, Math.max(0, (frc - 1) / 2));
    return x * x * (3 - 2 * x);
}

/** Sheet mass flow (kg/s) from a strut's chordwise flow speed, chord and thickness. */
export function sprayRate({ flowSpeed: u, chord: c, thickness: t }: { flowSpeed: number; chord: number; thickness: number }): number {
    if (!(u > 0) || !(t > 0) || !(c > 0)) return 0;
    const frc = u / Math.sqrt(G * c);
    return 0.37 * (t / c) * frc * RHO * u * t * t * froudeRamp(frc);
}
