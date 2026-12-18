// Foam and aerated-water optics (measured, not artist colours): fresh dense foam reflects ≈ 0.5,
// decaying to ≈ 0.05 residual lace (Koepke 1984; Whitlock 1982; Callaghan 2012: e-folding 0.2–10 s,
// 1–3 s in clean water — the wake grid's foam level decays on that scale); foam is very slightly
// cyan-white (Kokhanovsky 2004 / Dierssen 2019: R ≈ 0.30, 0.33, 0.35 at 650 / 550 / 450 nm), and
// the dilute bubble cloud around the white core shifts the water towards turquoise.
export const FOAM_ALBEDO_FRESH = 0.5;
export const FOAM_ALBEDO_RESIDUAL = 0.05;
/** RGB tint relative to 450 nm (R/R450, G/R450, B/R450). */
export const FOAM_TINT: readonly [number, number, number] = [0.3 / 0.35, 0.33 / 0.35, 1];
/** Subsurface bubble-cloud tint (Zhang 1998 via the Ocean Optics Web Book: dilute bubbles → green). */
export const BUBBLE_TINT: readonly [number, number, number] = [0.55, 0.85, 0.8];

/** Albedo of foam at a grid level 0…1 (1 = fresh, decaying with age). */
export const foamAlbedo = (level: number): number => FOAM_ALBEDO_RESIDUAL + (FOAM_ALBEDO_FRESH - FOAM_ALBEDO_RESIDUAL) * level;
