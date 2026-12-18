// The spectral wake's forcing elements from the simulator's state (pure): foil lift from the
// streamed per-panel circulation Γ (`/fcs/aux/ll_core/gamma`) on the latched panel geometry
// (`/fcs/panels`, each panel in the frame of a link of the vessel) — the vertical Kutta–Joukowski force
// ρΓ(V × (b − a)), as fcs-sim's ll_core computes it (core.py F_kj) — the struts' thickness as
// thin-ship source / sink pairs, the hull's contact test, and the packing for a band's uniforms.
import { Vector3, type Matrix4 } from 'three';
import { GAMMA_STALE_S, MAX_ELEMENTS, RHO, SIGMA_MIN } from './params';

export interface WakeElement { x: number; z: number; h: number; sigma: number; s: number; kind: 'P' | 'Q' }
export interface PanelSet { links: string[]; a: Float64Array; b: Float64Array; cp: Float64Array }
type Pt = { x: number; y: number; z: number };

export function panelSetFromMessage(m: { link_names: string[]; control_points: Pt[]; bound_a: Pt[]; bound_b: Pt[] }): PanelSet {
    const flat = (ps: Pt[]) => Float64Array.from(ps.flatMap((p) => [p.x, p.y, p.z]));
    return { links: [...m.link_names], a: flat(m.bound_a), b: flat(m.bound_b), cp: flat(m.control_points) };
}

/** 1 while Γ is fresh, 0 when older than 2 × GAMMA_STALE_S (linear between). */
export function staleFade(age: number): number {
    return Math.min(1, Math.max(0, 1 - (age - GAMMA_STALE_S) / GAMMA_STALE_S));
}

const _a = new Vector3(), _b = new Vector3(), _c = new Vector3(), _v = new Vector3(), _f = new Vector3();

export function liftElements(
    panels: PanelSet, gamma: ArrayLike<number>, fade: number,
    linkWorld: (name: string) => Matrix4 | null,
    waterVelocity: (p: Vector3, out: Vector3) => Vector3,
    seaHeight: (x: number, z: number) => number,
    out: WakeElement[],
    sigmaMin = SIGMA_MIN,
): void {
    const n = Math.min(panels.links.length, gamma.length);
    for (let i = 0; i < n; i++) {
        const m = linkWorld(panels.links[i]);
        if (!m) continue;
        _a.fromArray(panels.a, 3 * i).applyMatrix4(m);
        _b.fromArray(panels.b, 3 * i).applyMatrix4(m);
        _c.fromArray(panels.cp, 3 * i).applyMatrix4(m);
        waterVelocity(_c, _v);
        _f.copy(_v).cross(_b.sub(_a));                              // V × (b − a)
        const s = RHO * gamma[i] * _f.y * fade;
        const span = _b.length();                                   // |b − a| after the sub above
        out.push({ x: _c.x, z: _c.z, h: Math.max(0, seaHeight(_c.x, _c.z) - _c.y), sigma: Math.max(0.5 * span, sigmaMin), s, kind: 'P' });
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
