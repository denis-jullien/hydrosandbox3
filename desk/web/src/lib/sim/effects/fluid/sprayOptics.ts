// The spray's optics (spec 2026-09-27-spray-look-design.md): a splat's pixel coverage and the opacity
// from it, the droplets' phase function, the surface weight between the clear-water look and the lit
// haze, the glint lobe, the shadow lookup — pure, with the TSL mirrors the fluid composite and the
// thickness pass use — and the hooks the skies fill each frame.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { CustomBlending, OneFactor, Vector3, Vector4, type DepthTexture, type DirectionalLight, type Matrix4 } from 'three';
import { exp, float, length, max, min, mix, normalize, pow, select, smoothstep, uniform, vec3, vec4 } from 'three/tsl';

/** The smallest splat radius in thickness texels: smaller drops are drawn at it with their true area as
 *  the weight — a stable faint smudge instead of a pixel popping in and out, and wide enough (≈ 7 texel
 *  centres) for the footprint's sum to hold as the drop moves. */
export const R_MIN = 1.5;
/** From R_MIN to R_BLEND texels the footprint fades into the ray-masked splat (both hold the true area):
 *  a drop's centre coverage goes smoothly from the footprint's 3× peak to the mask's 1 instead of jumping. */
export const R_BLEND = 2 * R_MIN;
const smooth = (a: number, b: number, x: number): number => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
/** The smooth footprint k(u) = (1 − u²)² on u ∈ [0, 1]; its integral over the disc of radius R is πR²/3. */
export const footprint = (u: number): number => (u >= 1 ? 0 : (1 - u * u) ** 2);
/** A splat of projected bounding radius rPx and true (area-equivalent) radius rEffPx, in thickness texels:
 *  the radius its footprint is drawn at, the blend t towards the ray-masked splat (1 per covered texel)
 *  and the footprint's weight at the normalised distance u. The footprint sums to π·rEffPx², the true
 *  area, as the masked splat does: any blend holds it. */
export function splatFootprint(rPx: number, rEffPx = rPx): { drawR: number; t: number; footprintAt: (u: number) => number } {
    const drawR = Math.max(R_MIN, rPx);
    const scale = 3 * (rEffPx / drawR) ** 2;
    return { drawR, t: smooth(R_MIN, R_BLEND, rPx), footprintAt: (u) => scale * footprint(u) };
}
/** The ellipsoid |G (x − c)| = 1 (G symmetric, [a, b, c, d, e, f] = rows (a b c), (b d e), (c e f)) seen
 *  along the unit d: its projected area π·|G d| / |det G| and its mean chord 4 / (3 |G d|) — chord × area
 *  is its volume, whatever the direction. A flattened sheet particle seen edge-on covers far less than
 *  its bounding disc. */
export function ellipsoidProjection(g: readonly [number, number, number, number, number, number], d: readonly [number, number, number]): { area: number; meanChord: number } {
    const [a, b, c, dd, e, f] = g;
    const gd = Math.hypot(a * d[0] + b * d[1] + c * d[2], b * d[0] + dd * d[1] + e * d[2], c * d[0] + e * d[1] + f * d[2]);
    const det = a * (dd * f - e * e) - b * (b * f - e * c) + c * (b * e - dd * c);
    return { area: (Math.PI * gd) / Math.abs(det), meanChord: 4 / (3 * gd) };
}
export const alphaFromCoverage = (c: number): number => 1 - Math.exp(-Math.max(0, c));
/** The spray's opacity: 1 − e^(−c) for the haze (random sub-pixel drops: the pixel is uncovered with
 *  probability e^(−c)), min(1, c) for resolved drops (w = 1: a pixel inside a drop is covered — its
 *  shading already shows the background refracted through it), blended by the surface weight w. */
export const sprayAlpha = (c: number, w: number): number => {
    const k = Math.max(0, c);
    return (1 - w) * alphaFromCoverage(k) + w * Math.min(1, k);
};
/** The spray look's coverage scale (Graphics panel): opacity everywhere, × haze where the drops are
 *  sub-pixel (the surface weight w → 0: the distant, fine-drop mist). */
export const sprayCoverageScale = (opacity: number, haze: number, w: number): number => opacity * (haze + (1 - haze) * w);
/** The thickness pass's blend: a plain sum of its four channels. three's non-premultiplied
 *  AdditiveBlending is SrcAlpha·src + dst on the colour — with coverage × depth in the alpha it scaled
 *  every channel by that. */
export const THICKNESS_BLEND = { blending: CustomBlending, blendSrc: OneFactor, blendDst: OneFactor, blendSrcAlpha: OneFactor, blendDstAlpha: OneFactor } as const;
/** The spray's normal from the surface's cross product, facing the camera where there is no surface
 *  (the haze of sub-pixel drops) or the product is degenerate. */
export function safeSprayNormal(cross: [number, number, number], hasSurface: boolean): [number, number, number] {
    const l = Math.hypot(cross[0], cross[1], cross[2]);
    return hasSurface && l > 1e-12 ? [cross[0] / l, cross[1] / l, cross[2] / l] : [0, 0, 1];
}

/** Henyey–Greenstein (1/sr). */
export const hg = (mu: number, g: number): number => (1 - g * g) / (4 * Math.PI * Math.pow(1 + g * g - 2 * g * mu, 1.5));
export const PHASE_G = 0.7;
/** Dense spray scatters many times: more isotropic, whiter — s = ISO_BASE + ISO_GAIN·(1 − e^(−c/ISO_COVERAGE)). */
const ISO_BASE = 0.3, ISO_GAIN = 0.5, ISO_COVERAGE = 2;
export const isotropicShare = (c: number): number => ISO_BASE + ISO_GAIN * (1 - Math.exp(-Math.max(0, c) / ISO_COVERAGE));
/** The droplets' phase function; μ = −sunDir · toCamera (1: looking at the sun through the spray). */
export const sprayPhase = (mu: number, c: number): number => {
    const s = isotropicShare(c);
    return (1 - s) * hg(mu, PHASE_G) + s / (4 * Math.PI);
};
export const SCATTER_ALBEDO = 0.9;
/** takram's moonlight: the sun's illuminance along the moon's direction × 2.5·10⁻⁶ (its AtmosphereLight). */
export const MOON_ILLUMINANCE_SCALE = 2.5e-6;
/** The light the drops scatter towards the camera: the sun (shadowed by V) and the moon (no shadow, as in
 *  the rest of the scene) through the phase function at their angles μ, and the sky's upper half. */
export function sprayScatter(l: { sun: number; V: number; muSun: number; moon: number; muMoon: number; sky: number; c: number }): number {
    return SCATTER_ALBEDO * (l.sun * l.V * sprayPhase(l.muSun, l.c) + l.moon * sprayPhase(l.muMoon, l.c) + l.sky / (2 * Math.PI));
}
/** The drops' nominal diameter (m): the fluid's particle size. */
export const D_DROP = 0.005;

/** 1: the clear-water look (resolved drops, sPx px wide, or a dense sheet), 0: the lit haze. */
export const surfaceWeight = (sPx: number, c: number): number => Math.max(smooth(1.5, 4, sPx), smooth(2, 6, c));
/** Normalised Blinn-Phong D = (m + 2)/(2π)·cosH^m, m = 2/α² − 2 (∫ D cos θ dω = 1). */
export const glintLobe = (cosH: number, alpha: number): number => {
    const m = 2 / (alpha * alpha) - 2;
    return ((m + 2) / (2 * Math.PI)) * Math.pow(Math.max(0, cosH), m);
};
/** The glint's roughness α_g: broad on the haze (w = 0), crisp on resolved drops (w = 1). */
const GLINT_ALPHA_HAZE = 0.35, GLINT_ALPHA_DROP = 0.08;
export const glintAlpha = (w: number): number => GLINT_ALPHA_HAZE + (GLINT_ALPHA_DROP - GLINT_ALPHA_HAZE) * w;
export const GLINT_CAP = 4;
/** The glint's radiance per unit sun illuminance: F · D / 4, capped at GLINT_CAP / π. */
export const glintScale = (F: number, cosH: number, alpha: number): number => Math.min((F * glintLobe(cosH, alpha)) / 4, GLINT_CAP / Math.PI);

/** A world point in the sun's shadow map, as three's ShadowNode reads it (WebGPU: z in [0, 1], v flipped). */
export function shadowCoord(m: Matrix4, p: Vector3): { u: number; v: number; z: number; inside: boolean } {
    const q = new Vector4(p.x, p.y, p.z, 1).applyMatrix4(m);
    const u = q.x / q.w, v = 1 - q.y / q.w, z = q.z / q.w;
    return { u, v, z, inside: u >= 0 && u <= 1 && v >= 0 && v <= 1 && z <= 1 };
}
/** The sun's shadow depth map the spray compares against: null without one, or for a map that cannot be
 *  compared (three's VSM clears its compare function) — the spray then counts as lit. */
export function comparableShadowMap(light: DirectionalLight | null): DepthTexture | null {
    const d: DepthTexture | null = (light?.shadow?.map as { depthTexture?: DepthTexture } | null)?.depthTexture ?? null;
    return d && d.compareFunction != null ? d : null;
}

// ── TSL mirrors ──
export const tslFootprint = (u: any): any => { const t: any = float(1).sub(u.mul(u)).max(0); return t.mul(t); };
/** ellipsoidProjection's TSL mirror from G·d and det G: the area-equivalent radius √(|G d| / |det G|) and the mean chord. */
export const tslEllipsoidProjection = (Gd: any, detG: any): { rEff: any; meanChord: any } => {
    const l: any = Gd.length().max(1e-9);
    return { rEff: l.div(detG.abs().max(1e-30)).sqrt(), meanChord: float(4 / 3).div(l) };
};
export const tslAlpha = (c: any): any => float(1).sub(exp(c.max(0).negate()));
export const tslSprayAlpha = (c: any, w: any): any => mix(tslAlpha(c), c.max(0).min(1), w);
export const tslSafeNormal = (cr: any, hasSurface: any): any => select(hasSurface.and(length(cr).greaterThan(1e-12)), normalize(cr), vec3(0, 0, 1));
const tslHg = (mu: any, g: number): any => float((1 - g * g) / (4 * Math.PI)).div(pow(float(1 + g * g).sub(mu.mul(2 * g)), 1.5));
export const tslSprayPhase = (mu: any, c: any): any => {
    const s: any = float(ISO_BASE).add(float(ISO_GAIN).mul(float(1).sub(exp(c.max(0).div(-ISO_COVERAGE)))));
    return mix(tslHg(mu, PHASE_G), float(1 / (4 * Math.PI)), s);
};
export const tslSurfaceWeight = (sPx: any, c: any): any => max(smoothstep(1.5, 4, sPx), smoothstep(2, 6, c));
export const tslGlintScale = (F: any, cosH: any, w: any): any => {
    const a: any = mix(float(GLINT_ALPHA_HAZE), float(GLINT_ALPHA_DROP), w);
    const m: any = float(2).div(a.mul(a)).sub(2);
    const D: any = m.add(2).div(2 * Math.PI).mul(pow(cosH.max(0), m));
    return min(F.mul(D).div(4), GLINT_CAP / Math.PI);
};
export const tslShadowCoord = (M: any, pW: any): any => {
    const c: any = M.mul(vec4(pW, 1));
    const q: any = c.xyz.div(c.w);
    return vec3(q.x, q.y.oneMinus(), q.z);
};
/** shadowCoord's inside test on tslShadowCoord's result. */
export const tslShadowInside = (c: any): any => c.x.greaterThanEqual(0).and(c.x.lessThanEqual(1)).and(c.y.greaterThanEqual(0)).and(c.y.lessThanEqual(1)).and(c.z.lessThanEqual(1));

/** The spray look's uniforms, set from the saved settings (WaterEffects): 1 = the physical look. */
export const sprayLook = { opacity: uniform(1), haze: uniform(1), brightness: uniform(1), glint: uniform(1) };

// ── Hooks the sky fills each frame ──
/** The sky's sun, whose shadow map darkens the spray (null: none — the spray counts as lit). */
export const sunShadow: { light: DirectionalLight | null } = { light: null };
