// What the water shader reads from the effects layers (module uniforms / nodes, so the water's
// node graph is built once): the optics (σ, body albedo), the trail's texture (furrow, foam, bubbles,
// ripples), Poseidon's detail texture and the spectral wake's band textures.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { ClampToEdgeWrapping, Color, DataTexture, DepthTexture, HalfFloatType, LinearFilter, RepeatWrapping, Vector2, Vector3, Vector4 } from 'three';
import { StorageTexture } from 'three/webgpu';
import { float, max, min, smoothstep, texture, uniform, uniformArray } from 'three/tsl';
import { WATER_TYPES, effectiveSigma, type WaterTypeId } from './waterTypes';
import { EDGE_FADE } from './trail/params';

/** The refraction prepass's depth (the scene without the water, from this camera; Water.svelte sets it):
 *  the overlays' occluder, so the water surface does not hide them (from below, through it). */
export const prepassDepth = { tex: texture(new DepthTexture(1, 1)) as any, on: uniform(0) };

export const optics = {
    sigma: uniform(new Vector3(...WATER_TYPES.ocean.sigma)),
    body: uniform(new Color(...WATER_TYPES.ocean.body)),
};

export function applyOptics(id: WaterTypeId, visibility: number): void {
    optics.sigma.value.set(...effectiveSigma(id, visibility));
    optics.body.value.setRGB(...WATER_TYPES[id].body);
}

// The trail (wake trail & foam, trail/trailField.ts): (T turbulence, F foam, B bubbles, R ripple) per
// world cell at texel (wx mod N, wz mod N); one base texture node, so a rebuilt field (a quality
// change) only swaps its value (sampled clones read the base's); repeat wrapping (world-locked).
const blankTrail = new StorageTexture(1, 1);
blankTrail.type = HalfFloatType;
blankTrail.wrapS = blankTrail.wrapT = RepeatWrapping;
blankTrail.minFilter = blankTrail.magFilter = LinearFilter;
export const trail = {
    tex: texture(blankTrail),
    dx: uniform(0.15),
    n: uniform(1024),
    /** The window's centre (world, f32): the edge fade. */
    center: uniform(new Vector2()),
    on: uniform(0),
    /** 0: the trail layer hidden on the water (the Graphics panel's check), the field still runs. */
    show: uniform(1),
    /** The fine tile's centre modulo the texture period (f64-reduced, trail/sources fineTrailOffset). */
    fineOffset: uniform(new Vector2()),
};
const trailFade = (xz: any): any => {
    const L = trail.dx.mul(trail.n), d = xz.sub(trail.center).abs();
    const edge = max(d.x, d.y).div(L.mul(0.5));
    return smoothstep(float(1), float(1 - EDGE_FADE), edge).mul(trail.on);
};
/** (T, F, B, R) at world xz (coarse lookups: f32 world, ample at these cell sizes). */
export const trailSample = (xz: any): any => trail.tex.sample(xz.div(trail.dx.mul(trail.n))).level(float(0)).mul(trailFade(xz)).mul(trail.show);
/** (T, F, B, R) at a fine-tile local position (exact ~100 km out): uv = (local + fineOffset) / L. */
export const trailSampleFine = (local: any, worldXZ: any): any =>
    trail.tex.sample(local.add(trail.fineOffset).div(trail.dx.mul(trail.n))).level(float(0)).mul(trailFade(worldXZ)).mul(trail.show);
/** Poseidon's detail texture (trail/detailTexture.ts), baked once by the trail field. */
const blankDetail = new DataTexture(new Uint8Array([104, 104, 104, 104]), 1, 1);
blankDetail.needsUpdate = true;
export const detail = texture(blankDetail);
/** The run-up hump at each strut's leading edge (trail/runup.ts): per item fine-tile-local x, z, height, σ. */
export const runup = {
    items: uniformArray(Array.from({ length: 8 }, () => new Vector4()), 'vec4'),
    count: uniform(0, 'int'),
};

// The spectral wake's bands as the water samples them: each band writes its own n² texture
// (η, ∂η/∂x, ∂η/∂z, fold) per cell; texel i ↔ band-relative position i·dx. The slot holds one texture
// node whose value the owner swaps when the bands are built (sampled clones read the base's), so a
// quality change or the FFT fallback only changes the value. wake.ts sets the uniforms each frame.
export function bandTexture(n: number): StorageTexture {
    const t = new StorageTexture(n, n);
    t.type = HalfFloatType;
    t.wrapS = t.wrapT = ClampToEdgeWrapping;
    t.minFilter = t.magFilter = LinearFilter;
    t.generateMipmaps = false;
    return t;
}
/** A slot's texture while no band owns it. */
export const BLANK_BAND = bandTexture(4);
function bandSlot() {
    return {
        tex: texture(BLANK_BAND),
        /** The band's cell-0 corner, world (f32: the coarse tiles' sampling). */
        origin: uniform(new Vector2()),
        /** The fine tile's centre minus the band's origin (f64 on the CPU). */
        fine: uniform(new Vector2()),
        dx: uniform(1),
        /** Texels (cells) per side of the current texture: set with it. */
        n: uniform(4),
        on: uniform(0),
        /** The origin in f64 (for the fine tile's offset). */
        originF64: [0, 0] as [number, number],
    };
}
export type BandSlot = ReturnType<typeof bandSlot>;
export const wakeBands = {
    broad: bandSlot(),
    strut: bandSlot(),
    /** 1: the wake displaces the surface; 0: the exact surface (slopes kept). */
    height: uniform(1),
    /** The fine tile: centre x, z (world), half size (−1: no fine tile). */
    fineBox: uniform(new Vector3(0, 0, -1)),
    /** The bands' smoothed heading (eased toward the velocity, 0 at rest): the fine tile keeps the boat a
     *  quarter of its length from its front along it. null while no wake runs. */
    forwardF64: null as [number, number] | null,
};

/** (η, ∂η/∂x, ∂η/∂z, fold) at a band-relative position; 0 outside the band or while it is off. */
export const bandSample = (b: BandSlot, rel: any): any => {
    const cells = rel.div(b.dx);
    const uv = cells.add(0.5).div(b.n);
    const edge = min(min(cells.x, cells.y), min(b.n.sub(1).sub(cells.x), b.n.sub(1).sub(cells.y)));
    const inside = smoothstep(0, 2, edge).mul(b.on);
    return b.tex.sample(uv).level(float(0)).mul(inside);    // level 0: sampled in the vertex stage too
};
