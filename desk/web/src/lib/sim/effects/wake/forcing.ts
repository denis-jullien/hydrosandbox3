// The spectral wake's forcing elements from the plant's state (pure): foil lift from the force of each
// strip of the solver (`/fcs/view/loads`) at its point in the lattice of `/fcs/scene`, moved with the
// frame that carries it; the struts' thickness as thin-ship source / sink pairs; the hull's contact
// test and the part of its load that is not static; and the packing for a band's uniforms.
import { Vector3, type Matrix4 } from 'three';
import type { CraftSceneMsg } from '$lib/vessel/scene';
import { FORCE_STALE_S, MAX_ELEMENTS, RHO, SIGMA_MIN } from './params';

export interface WakeElement { x: number; z: number; h: number; sigma: number; s: number; kind: 'P' | 'Q' }
/** The strips of the lattice of `/fcs/scene`: the frame that carries each strip, its point (body FSD
 *  at zero angles, m) and its width (m). */
export interface StripSet { frames: string[]; points: Float64Array; widths: Float64Array }

/** The strips of a scene. A strip is carried by the frame of a mesh of its triangles; a strip with
 *  triangles on a moving surface and on its part is carried by the part (a flap turns behind it). */
export function stripsOfScene(scene: Pick<CraftSceneMsg, 'lattice' | 'meshes' | 'frames'>): StripSet {
    const { ring_corners: c, ring_strip, strip_points } = scene.lattice;
    const n = strip_points.length / 3;
    const frames = new Array<string>(n).fill('');
    const surfaces = new Set(scene.frames.filter((f) => f.kind === 'surface').map((f) => f.name));
    for (const moving of [true, false]) for (const m of scene.meshes) {
        if (surfaces.has(m.frame) !== moving) continue;
        for (let i = 0; i < m.strip.length; i++) if (m.strip[i] >= 0) frames[m.strip[i]] = m.frame;
    }
    // The bound edge of a ring (corners 0 and 1) goes across the strip.
    const widths = new Float64Array(n);
    for (let r = 0; r < ring_strip.length; r++) {
        const o = 12 * r;
        widths[ring_strip[r]] = Math.hypot(c[o + 3] - c[o], c[o + 4] - c[o + 1], c[o + 5] - c[o + 2]);
    }
    return { frames, points: Float64Array.from(strip_points), widths };
}

/** 1 while the strip forces are fresh, 0 when older than 2 × FORCE_STALE_S (linear between). */
export function staleFade(age: number): number {
    return Math.min(1, Math.max(0, 1 - (age - FORCE_STALE_S) / FORCE_STALE_S));
}

const _p = new Vector3(), _v = new Vector3(), _f = new Vector3();

/** One element for each strip below the sea: the upward part of its force (`force`: 3 S, N, body FSD),
 *  as the pressure load of the water above it. The forces are those of the solver; the bands divide a
 *  load by RHO, so a load is scaled by RHO / the density of the run. A strip above the sea gives none. */
export function liftElements(
    strips: StripSet, force: ArrayLike<number>, fade: number, densityKgm3: number,
    body: Matrix4, frameWorld: (name: string) => Matrix4 | null,
    seaHeight: (x: number, z: number) => number,
    out: WakeElement[],
    sigmaMin = SIGMA_MIN,
): void {
    if (force.length !== 3 * strips.frames.length) return;         // another craft, or a scene not come yet
    for (let i = 0; i < strips.frames.length; i++) {
        const m = frameWorld(strips.frames[i]);
        if (!m) continue;
        _p.fromArray(strips.points, 3 * i).applyMatrix4(m);
        const h = seaHeight(_p.x, _p.z) - _p.y;
        if (!(h > 0)) continue;
        const e = body.elements;                                    // the body's axes in the world: their y rows
        _f.fromArray(force, 3 * i);
        const up = e[1] * _f.x + e[5] * _f.y + e[9] * _f.z;
        out.push({ x: _p.x, z: _p.z, h, sigma: Math.max(0.5 * strips.widths[i], sigmaMin), s: ((up * RHO) / densityKgm3) * fade, kind: 'P' });
    }
}

/** The part of the hull's load that its static pressure does not have (`/fcs/view/loads`): V upward
 *  forces (N), their points (3 V, body FSD, m) and widths (m). */
export interface HullLift { lift: ArrayLike<number>; point: ArrayLike<number>; width: ArrayLike<number> }

/** One element for each value, at the sea surface, as the foil's strips: slamming, lift from speed and
 *  the loss at the transom (below 0). Its static pressure is the band's raster of the hull map. */
export function hullElements(hull: HullLift, fade: number, densityKgm3: number, body: Matrix4, out: WakeElement[], sigmaMin = SIGMA_MIN): void {
    for (let i = 0; i < hull.lift.length; i++) {
        _p.fromArray(hull.point as number[], 3 * i).applyMatrix4(body);
        out.push({ x: _p.x, z: _p.z, h: 0, sigma: Math.max(0.5 * hull.width[i], sigmaMin), s: ((hull.lift[i] * RHO) / densityKgm3) * fade, kind: 'P' });
    }
}

export interface StrutContact { point: Vector3; bottom: Vector3; chordDir: Vector3; chord: number; thickness: number; flowSpeed: number }

export function strutElements(struts: readonly StrutContact[], out: WakeElement[], sigmaMin = SIGMA_MIN): void {
    for (const e of struts) {
        const depth = e.point.y - e.bottom.y;
        if (!(depth > 0) || !(e.flowSpeed > 0)) continue;
        const dz = depth / 4, q = e.flowSpeed * e.thickness * dz, half = e.chord / 2;
        const sigma = Math.max(e.thickness, sigmaMin);
        const lx = e.point.x - e.chordDir.x * half, lz = e.point.z - e.chordDir.z * half;
        const tx = e.point.x + e.chordDir.x * half, tz = e.point.z + e.chordDir.z * half;
        for (let m = 0; m < 4; m++) {
            const h = (m + 0.5) * dz;
            out.push({ x: lx, z: lz, h, sigma, s: q, kind: 'Q' });
            out.push({ x: tx, z: tz, h, sigma, s: -q, kind: 'Q' });
        }
    }
}

export interface HullMapLike { nx: number; nz: number; x0: number; z0: number; cell: number; data: Float32Array }

/** Whether any sampled bottom cell (every 4th) lies below the sea. The sea (a JS sum over its
 *  components) is evaluated only under cells whose posed bottom is below `seaBound` (the sea's
 *  height bound, Σ amplitudes): foilborne, none. */
export function hullWet(map: HullMapLike, pose: Matrix4, seaHeight: (x: number, z: number) => number, seaBound = Infinity): boolean {
    for (let k = 0; k < map.nz; k += 4) for (let i = 0; i < map.nx; i += 4) {
        const bottom = map.data[2 * (k * map.nx + i)];
        if (bottom >= 1e5) continue;                               // empty cell
        _v.set(map.x0 + (i + 0.5) * map.cell, bottom, map.z0 + (k + 0.5) * map.cell).applyMatrix4(pose);
        if (_v.y < seaBound && _v.y < seaHeight(_v.x, _v.z)) return true;
    }
    return false;
}

let warned = false;
const order: number[] = [];
export function packElements(els: readonly WakeElement[], ox: number, oz: number, out: Float32Array): number {
    const n = Math.min(els.length, MAX_ELEMENTS);
    if (els.length > MAX_ELEMENTS && !warned) {
        warned = true;
        console.warn(`[wake] ${els.length} forcing elements, the ${MAX_ELEMENTS} shallowest kept`);
    }
    // Shallowest first: the GPU's element loop stops at the first too deep for the mode (CULL_KH).
    order.length = 0;
    for (let j = 0; j < els.length; j++) order.push(j);
    order.sort((a, b) => els[a].h - els[b].h || a - b);
    for (let j = 0; j < n; j++) {
        const e = els[order[j]], o = 8 * j;
        out[o] = e.x - ox; out[o + 1] = e.z - oz; out[o + 2] = e.h; out[o + 3] = e.sigma;
        out[o + 4] = e.kind === 'P' ? e.s : 0; out[o + 5] = e.kind === 'Q' ? e.s : 0; out[o + 6] = 0; out[o + 7] = 0;
    }
    return n;
}

export const offsetF32 = (a: number, b: number): number => Math.fround(a - b);
