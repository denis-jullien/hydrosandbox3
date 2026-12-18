// The underwater optics (spec 2026-10-03-underwater-view-design §3), as plain numbers: the TSL in
// nodes.ts mirrors these and is checked live. Up is +y (three space).

export const beerLambert = (sigma: number, d: number): number => Math.exp(-sigma * Math.max(0, d));

/** One channel seen through d metres of water: attenuated, plus the in-scattered light it lost. */
export function fogChannel(scene: number, sigma: number, d: number, inscatter: number): number {
    const T = beerLambert(sigma, d);
    return scene * T + (1 - T) * inscatter;
}

/** The part of a ray (from camY along a unit direction with y component dirY, dist long) below the
 *  surface at surfaceY. `startsWet`: the ray starts in the water (the composite: the pixel's near-plane point
 *  under the wavy surface — on the waterline the camera is at the level, neither below nor above it). */
export function underwaterLength(camY: number, dirY: number, dist: number, surfaceY: number, startsWet = camY < surfaceY): number {
    if (Math.abs(dirY) < 1e-9) return startsWet ? dist : 0;
    const tSurface = (surfaceY - camY) / dirY;                       // where the ray meets the surface
    if (startsWet) return dirY < 0 ? dist : Math.min(dist, Math.max(0, tSurface));   // down: it stays in
    return tSurface > 0 ? Math.max(0, dist - tSurface) : 0;
}

/** The tolerance (m) under the sea surface before a visible point counts as under the water: the mesh's
 *  height against the analytic one, its vertices sparser (a crest sagging deeper between them) with distance. */
export const sunkTolerance = (dist: number): number => SUNK_TOLERANCE_M + SUNK_TOLERANCE_PER_M * dist;
export const SUNK_TOLERANCE_M = 0.05, SUNK_TOLERANCE_PER_M = 0.002;

/** Whether the visible point (camera height, ray's y, distance along it) lies under the sea surface at its
 *  place (`surfaceY`): a ray from above that slipped under the water mesh. The composite's twin. */
export function sunkHit(camY: number, dirY: number, dist: number, surfaceY: number): boolean {
    return camY + dirY * dist < surfaceY - sunkTolerance(dist);
}

/** A sunk ray's length in water: through the water above its point along the ray (capped at the ray). */
export function sunkLength(camY: number, dirY: number, dist: number, surfaceY: number): number {
    const under = Math.max(0, surfaceY - (camY + dirY * dist));
    return Math.min(dist, under / Math.max(Math.abs(dirY), 1e-3));
}

/** The underwater view's σ as a fraction of the water type's (the surface's colour): the vessel readable
 *  from below — green 1/e at ≥ 25 m, red ≥ 7 m for every type (coastal ≈ 26 m / 11 m). */
export const UNDERWATER_SIGMA_SCALE = 0.15;

/** The surface seen from below mirrors (total internal reflection) — kept only near edge-on, the
 *  waterline's strip: cos θ of 0.17 (≈ 80°) → none, 0.07 (≈ 86°) → GRAZING_MAX (partial: the scene
 *  behind still shows). underside.ts mirrors it, and keeps it off where the vessel is behind. */
export const GRAZING_COS_NONE = 0.17, GRAZING_COS_FULL = 0.07, GRAZING_MAX = 0.75;
export function grazingMirror(cosI: number): number {
    const t = Math.max(0, Math.min(1, (GRAZING_COS_NONE - cosI) / (GRAZING_COS_NONE - GRAZING_COS_FULL)));
    return t * t * (3 - 2 * t) * GRAZING_MAX;
}

const IOR = 1.333;
/** Fresnel transmission (Schlick, F0 0.02) for a ray from below at cos θ; 0 beyond the critical angle. */
export function transmissionFromBelow(cosI: number): number {
    const k = 1 - IOR * IOR * (1 - cosI * cosI);
    return k > 0 ? 1 - (0.02 + 0.98 * Math.pow(1 - Math.sqrt(k), 5)) : 0;
}
/** The ripples' mottle seen from below (underside.ts): a facet at cosR passes the light above with its own
 *  transmission against the smooth surface's at cosI, × 1.2, clamped to 0.25 … 1.8; over the vessel
 *  (skyBehind false) it acts at 35 %. */
export function mottleFactor(cosR: number, cosI: number, skyBehind: boolean): number {
    const m = Math.min(1.8, Math.max(0.25, 1 + (transmissionFromBelow(cosR) - transmissionFromBelow(cosI)) * 1.2));
    const w = skyBehind ? 1 : 0.35;
    return 1 + (m - 1) * w;
}
