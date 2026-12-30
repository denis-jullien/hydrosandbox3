// The strut spray as a particle fluid: the vendored Particles4All solver (p4a/, MIT) on three's
// device, fed each frame with every surface-piercing strut's sheet — one inline sheet (the rooster
// tail) from its trailing edge, emitted by area as a regular lattice (emitterPlan) —, our hull map
// (contact), the sea (landing) and the wake grid's deposit buffers (foam, ripples). Positions live
// relative to an anchor near the boat (float32 cannot hold a sub-step's displacement ~100 km from the
// world origin: anchorFor). The renderer (surface.ts) reads two three storage buffers filled by GPU
// copies: `pos` (anchor-relative smoothed centres, w alive) and `nrm` (the ellipsoid matrices).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector3 } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import { instancedArray, uniform } from 'three/tsl';
import { MAX_EMITTERS, P4ASim, SPAWN_K_WGSL } from './p4a/sim';
import { INLINE_LAUNCH, SPAWN_AGES, SPAWN_K } from '../sheet';
import type { HullMap } from '../hullMap';
import { landingDeposits } from '../trail/sources';
import { DEPOSIT_SCALE } from '../trail/params';
import { directTexel, gridHeights, seaBound, waveUniforms } from '$lib/waves/surface';

/** The smallest particle spacing (m); the kernel radius is two spacings. */
export const D0 = 0.005;
/** The spacing (m) at which full sheets of these strut chords fit in 70 % of a pool of `count`
 *  particles (above that share the plan thins them, poolScale), D0 at least. The need is the sheet
 *  area of a strut (its band × 0.8·U for the time of flight of its top) by the lattice × the two
 *  layers, at chord Froude number 5 (a choice: the POC at 25 kt has 4.3, the MiniPOC at 6 m/s 6.6). */
export function sprayD(chords: readonly number[], count: number): number {
    let need = 0;                                                   // particles × spacing² (m²)
    for (const c of chords) {
        const u = 5 * Math.sqrt(9.81 * c);
        const flight = (2 * 0.64 * u * Math.sin((INLINE_LAUNCH.theta1 * Math.PI) / 180)) / 9.81;
        need += (2 * Math.min(0.5 * c, 0.3) * 0.8 * u * flight) / 1.25 ** 2;
    }
    return Math.max(D0, Math.sqrt(need / (0.7 * count)));
}
/** Floats per emitter side in the sheet spawn grids (sheet.spawnGrid). */
export const SIDE_FLOATS = SPAWN_K * SPAWN_AGES.length * 6;
/** Lattice spacing of new particles, in spacings: slightly under-dense (Particles4All's hose). */
const LATTICE = 1.25;
/** Anchor cell and the distance that re-anchors (m). */
const ANCHOR_CELL = 32, ANCHOR_REACH = 16;
/** New particles per frame at most. */
const MAX_EMIT = 8192;

/** Sheet layers stacked along its normal: two thin ones at ×1 (a film, not a row of beads, for the
 *  anisotropic kernels), more with the intensity ×, at most 6. */
export const sheetLayers = (boost: number): number => Math.max(2, Math.min(6, 1 + Math.round(Math.sqrt(Math.max(boost, 1)))));

export interface EmitterPlan { table: Uint32Array; nEmit: number; emitters: number; carry: number[]; index: number[]; path: number[] }

/** Per emitter (band height, flow speed): columns across the band × rows along the frame's path (the
 *  exit speed 0.8·U, fractional rows carried to the next frame) × `layers`; every emitter's rows scaled
 *  together by `scale` (the spray level, a filling pool) and to fit `maxTotal` — thinned, none dropped;
 *  the table (start, columns, rows, layers) for the emit kernel, the input index and the frame's path in
 *  rows (`path`) of each entry, the total. */
export function emitterPlan(inputs: readonly { band: number; flowSpeed: number }[], dt: number, layers: number, carry: readonly number[], scale = 1, maxTotal = Infinity, d = D0): EmitterPlan {
    const table = new Uint32Array(MAX_EMITTERS * 4);
    const next = inputs.map((_, k) => carry[k] ?? 0);
    const index: number[] = [], path: number[] = [];
    const n = Math.min(inputs.length, MAX_EMITTERS);
    const cols = inputs.map((e) => (e.flowSpeed > 0 && e.band > 0 ? Math.max(1, Math.round(e.band / (LATTICE * d))) : 0));
    const raw = inputs.map((e) => (e.flowSpeed > 0 && e.band > 0 ? (0.8 * e.flowSpeed * dt) / (LATTICE * d) : 0));
    let want = 0, carryRoom = 0;
    for (let k = 0; k < n; k++) {
        want += cols[k] * raw[k] * layers;
        carryRoom += cols[k] * layers;               // the carried fraction adds at most one row each
    }
    const s = Math.max(0, Math.min(scale, want > 0 ? Math.max(0, maxTotal - carryRoom) / want : 1));
    let nEmit = 0, emitters = 0;
    for (let k = 0; k < n; k++) {
        if (cols[k] === 0) continue;
        const rowsWanted = raw[k] * s + next[k];
        const rows = Math.floor(rowsWanted);
        next[k] = rowsWanted - rows;
        const count = cols[k] * rows * layers;
        if (count === 0) continue;
        table.set([nEmit, cols[k], rows, layers], emitters * 4);
        index.push(k);
        path.push(raw[k] * s);
        nEmit += count;
        emitters++;
    }
    return { table, nEmit, emitters, carry: next, index, path };
}

/** Emission share for the pool's fill (live particles of `cap`): full under 70 %, none at 95 % — so a
 *  filling pool thins every strut instead of the emit kernel starving the later ones. */
export const poolScale = (live: number, cap: number): number => Math.min(1, Math.max(0, (0.95 * cap - live) / (0.25 * cap)));

/** The trailing edge from the spawn grid's first row (the sheet A0 after it): position and velocity
 *  backed up ballistically along the path relative to the strut (the WGSL emitter's mirror). */
export function edgeFromRow(row: readonly number[], vRow: readonly number[], vStrut: readonly number[], a0: number, g: number): { p: number[]; v: number[] } {
    const v = [vRow[0], vRow[1] + g * a0, vRow[2]];
    const p = [0, 1, 2].map((k) => row[k] - (v[k] - vStrut[k]) * a0 + (k === 1 ? 0.5 * g * a0 * a0 : 0));
    return { p, v };
}

/** The spray comes back from level 0: the frozen pool is cleared (it would resume mid-air). */
export const resumed = (previous: number, level: number): boolean => previous <= 0 && level > 0;

/** Nothing to simulate this frame: no live particle, none emitted, no anchor shift. */
export const idle = (live: number, emitted: number, shift: readonly number[] | null): boolean => live === 0 && emitted === 0 && !shift;

/** The step the solver takes for a frame (≤ 1/30 s: slower frames run in slow motion); the emitter
 *  plans with the same (else a hitch packs its rows denser than rest and they burst). */
export const simDt = (dt: number): number => Math.min(dt, 1 / 30);

/** The anchor for a boat at (x, z): kept while within ANCHOR_REACH, else whole ANCHOR_CELL cells,
 *  with the shift every particle takes. */
/** The wake bands' origins relative to the fluid's anchor (the WGSL wakeB0 / wakeB1): per band
 *  x, z, dx, N; zeros for a missing band. */
export function wakeSlots(bands: readonly { ox: number; oz: number; dx: number; n: number }[], anchor: { x: number; z: number }): Float32Array {
    const out = new Float32Array(8);
    bands.slice(0, 2).forEach((b, i) => out.set([Math.fround(b.ox - anchor.x), Math.fround(b.oz - anchor.z), b.dx, b.n], 4 * i));
    return out;
}

export function anchorFor(x: number, z: number, anchor: readonly [number, number] | null): { anchor: [number, number]; shift: [number, number, number] | null } {
    if (anchor && Math.max(Math.abs(x - anchor[0]), Math.abs(z - anchor[1])) <= ANCHOR_REACH) return { anchor: [anchor[0], anchor[1]], shift: null };
    const next: [number, number] = [Math.round(x / ANCHOR_CELL) * ANCHOR_CELL, Math.round(z / ANCHOR_CELL) * ANCHOR_CELL];
    return { anchor: next, shift: anchor ? [next[0] - anchor[0], 0, next[1] - anchor[1]] : null };
}

/** A device (and mode) that can run the solver's kernels (256-wide workgroups, ≤ 7 storage buffers
 *  per stage), else an error — the spray layer drops with a note instead of failing on the GPU. */
export function checkDevice(device: { limits: Record<string, number> }, compatibilityMode: boolean): void {
    if (compatibilityMode) throw new Error('fluid spray: WebGPU compatibility mode');
    const l = device.limits;
    if (l.maxComputeInvocationsPerWorkgroup < 256 || l.maxComputeWorkgroupSizeX < 256) throw new Error('fluid spray: workgroup size limit < 256');
    // The landing kernel binds 10 (particles, sea, deposits, the wake bands' η, the splash momentum): the viewer asks for 10.
    if (l.maxStorageBuffersPerShaderStage < 10) throw new Error('fluid spray: storage buffer limit < 10');
}

/** `build()` inside a validation error scope: WebGPU reports shader / pipeline errors asynchronously,
 *  so they go to `onError` (the layer then drops) instead of past the guard. */
export function withValidation<T>(device: { pushErrorScope(f: string): void; popErrorScope(): Promise<{ message: string } | null> }, build: () => T, onError: (message: string) => void): T {
    device.pushErrorScope('validation');
    try {
        return build();
    } finally {
        device.popErrorScope().then((e) => { if (e) onError(e.message); }, () => {});
    }
}

export interface FluidEmitter { flowSpeed: number; rate: number; velocity: { x: number; y: number; z: number } }

export class FluidSim {
    readonly count: number;
    readonly pos: any;
    readonly nrm: any;
    readonly anchor = new Vector3();
    readonly anchorU = uniform(new Vector3());
    /** The wake grid's deposit buffers (TSL atomics), cell size, cells per side, whether it runs. */
    deposits: { bubbles: any; ripple: any; dx: number; n: number; on: boolean } | null = null;
    /** The spectral wake's η buffers (TSL storage) and band origins (f64): the spray lands on sea +
     *  wake; null: the sea alone (the exact surface, or no wake). */
    wakeHeights: { buffers: any[]; bands: { ox: number; oz: number; dx: number; n: number }[] } | null = null;
    /** The strut band's splash-momentum deposits (TSL atomics): the landings push the wave solver; null: none. */
    splash: any | null = null;
    lastSubsteps = 0;
    private anchored: [number, number] | null = null;
    /** A GPU validation error from building the solver (the next step throws: the layer drops). */
    private failure: string | null = null;
    private sim: P4ASim | null = null;
    private readonly spawn = new Float32Array(MAX_EMITTERS * 2 * SPAWN_K_WGSL * 2 * 4);
    private carry: number[] = [];
    private hullMap: HullMap | null = null;
    private readonly hullPose = new Matrix4();
    private readonly m = new Matrix4();
    private readonly mInv = new Matrix4();

    constructor(count: number, readonly spacing = D0) {
        this.count = count;
        this.pos = instancedArray(count, 'vec4');
        this.nrm = instancedArray(count * 2, 'vec4');   // ellipsoid G: G00 G01 G02 G11 | G12 G22 bound n
    }

    /** The hull map and its frame's world matrix (hullMap.ts), or null. */
    setHull(map: HullMap | null, pose: Matrix4): void {
        if (map !== this.hullMap) {
            this.hullMap = map;
            this.sim?.setHull(map ? map.data : null, map?.x0, map?.z0, map?.cell);
        }
        this.hullPose.copy(pose);
    }

    /** One frame of `dt` (s of sim time: the effects step by the sim time the scene advanced). grids: sheet spawn grids (2 sides per emitter, list order; the inline sheet uses
     *  side +), live[k]: emitter k has one; emitters[k]: flow speed, spray rate (0 → no emission),
     *  strut velocity; layers: sheet layers (intensity ×); level: the spray level (0…1: thins the
     *  sheet); vessel: the waves' fade centre. */
    step(renderer: WebGPURenderer, vessel: Vector3, grids: Float32Array, live: readonly boolean[], emitters: readonly FluidEmitter[], dt: number, layers: number, level = 1): void {
        if (this.failure) throw new Error(this.failure);
        // No sim time this frame (paused): nothing moves (a zero step would zero every velocity: v = Δx / dt).
        if (!(dt > 0)) return;
        const backend = (renderer as any).backend;
        const device = backend?.device;
        if (!device) return;
        if (!this.sim) {
            checkDevice(device, backend.compatibilityMode === true);
            const profile = typeof location !== 'undefined' && location.search.includes('fluidprof');
            this.sim = withValidation(device, () => new P4ASim(device, this.count, { spacing: this.spacing }, profile), (m) => { this.failure = `fluid spray: ${m}`; });
            if (profile) (globalThis as any).__fluidProfile = this;
            if (this.hullMap) this.sim.setHull(this.hullMap.data, this.hullMap.x0, this.hullMap.z0, this.hullMap.cell);
        }
        const a = anchorFor(vessel.x, vessel.z, this.anchored);
        this.anchored = a.anchor;
        this.anchor.set(a.anchor[0], 0, a.anchor[1]);
        this.anchorU.value.copy(this.anchor);
        this.m.makeTranslation(-this.anchor.x, 0, -this.anchor.z).multiply(this.hullPose);
        this.mInv.copy(this.m).invert();
        this.sim.setHullPose(this.mInv.elements, this.m.elements);
        const u = waveUniforms as any;
        const seaBuffer = backend.get(gridHeights.value)?.buffer;
        if (!seaBuffer) return;                                  // the water has not made its first grid
        this.sim.setWave(seaBuffer, directTexel, {
            fade: u.fadeRadius.value, bound: seaBound.value, direct: u.direct.value, cx: u.center.value.x, cz: u.center.value.y, ax: this.anchor.x, az: this.anchor.z,
            side: u.grid.value > 0 ? u.side.value : 0, cell: u.cell.value, firstX: u.first.value.x, firstZ: u.first.value.y,
        });
        // Emission: the band of each live emitter's sheet (spawn row 0), by area.
        const inputs = emitters.map((e, k) => {
            if (!live[k] || !(e.rate > 0)) return { band: 0, flowSpeed: 0 };
            const f0 = 2 * k * SIDE_FLOATS, f1 = f0 + (SPAWN_K - 1) * 6;
            return { band: Math.hypot(grids[f1] - grids[f0], grids[f1 + 1] - grids[f0 + 1], grids[f1 + 2] - grids[f0 + 2]), flowSpeed: e.flowSpeed };
        });
        const h = simDt(dt);
        const plan = emitterPlan(inputs, h, layers, this.carry, Math.min(1, level) * poolScale(this.sim.liveCount, this.count), MAX_EMIT, this.spacing);
        this.carry = plan.carry;
        plan.index.forEach((k, slot) => {
            for (let j = 0; j < SPAWN_K; j++) {
                const f = 2 * k * SIDE_FLOATS + j * 6;
                const o = (slot * 2 * SPAWN_K_WGSL * 2 + j * 2) * 4;
                this.spawn.set([grids[f] - this.anchor.x, grids[f + 1], grids[f + 2] - this.anchor.z, 1], o);
                this.spawn.set([grids[f + 3], grids[f + 4], grids[f + 5], 0], o + 4);
            }
            const v = emitters[k].velocity;                     // side-1 slot 0: the strut velocity, then the rows' lead
            this.spawn.set([v.x, v.y, v.z, 0, plan.carry[k], plan.path[slot], 0, 0], (slot * 2 + 1) * SPAWN_K_WGSL * 2 * 4);
        });
        if (this.deposits) {
            const d = this.deposits;
            const bubbles = d.on ? backend.get(d.bubbles.value)?.buffer ?? null : null, ripple = d.on ? backend.get(d.ripple.value)?.buffer ?? null : null;
            const per = landingDeposits(this.sim.landingMass, d.dx);
            this.sim.setWake(bubbles, ripple, d.dx, d.n, per.bubbles / DEPOSIT_SCALE, per.ripple / DEPOSIT_SCALE);
        }
        if (this.wakeHeights) {
            const w = this.wakeHeights;
            this.sim.setWakeHeights(w.buffers.map((b) => backend.get(b.value)?.buffer ?? null), wakeSlots(w.bands, this.anchor));
        } else {
            this.sim.setWakeHeights([null, null], new Float32Array(8));
        }
        this.sim.setSplash(this.splash ? backend.get(this.splash.value)?.buffer ?? null : null);
        const outPos = backend.get(this.pos.value)?.buffer, outG = backend.get(this.nrm.value)?.buffer;
        // Nothing alive, emitted or shifted (the live count reads back a frame or two late): skip the frame.
        if (idle(this.sim.liveCount, plan.nEmit, a.shift)) return;
        this.sim.step(h, plan.emitters > 0 ? this.spawn : null, plan.nEmit, a.shift, outPos, outG, plan.table, plan.emitters);
        this.lastSubsteps = this.sim.lastSubsteps;
    }

    /** Every particle removed (the spray came back from level 0). */
    clear(): void {
        this.sim?.clear();
    }

    /** The solver's per-pass GPU profile (ms per frame), when profiling. */
    profile(): Record<string, number> | null {
        return this.sim?.prof?.take() ?? null;
    }

    dispose(): void {
        this.sim?.dispose();
        this.sim = null;
    }
}
