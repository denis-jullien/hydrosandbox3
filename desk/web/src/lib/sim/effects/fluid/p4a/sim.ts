// Adapted from Particles4All (https://github.com/matsuoka-601/Particles4All), src/sim.js —
// Copyright (c) 2026 matsuoka-601, MIT License (see LICENSE-Particles4All next to this file).
// Position Based Fluids (Macklin & Müller 2013) with Akinci 2013 surface tension, raw WebGPU on
// three's device. Changes: a hashed cell table instead of the box grid (open air), no boundary
// particles / rigid bodies (our hull height map instead), an emitter into the free tail, death on
// landing on the wave surface (feeding the wake grid), sub-steps of 1/200 s at most, anchor-relative positions,
// Yu & Turk anisotropic kernels; the smoothed centres / ellipsoid matrices are copied into three storage
// buffers each frame for the renderer.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DIRECT_AT } from '$lib/waves/surface';
import * as S from './wgsl';

// The project carries no @webgpu/types: the few WebGPU types this module names, loosely.
type GPUDevice = any; type GPUBuffer = any; type GPUComputePipeline = any; type GPUBindGroup = any;
type GPUBindGroupEntry = any; type GPUComputePassEncoder = any;
const GPUBufferUsage = (globalThis as any).GPUBufferUsage ?? { MAP_READ: 0x01, STORAGE: 0x80, COPY_SRC: 0x04, COPY_DST: 0x08, UNIFORM: 0x40, QUERY_RESOLVE: 0x200 };
const GPUMapMode = (globalThis as any).GPUMapMode ?? { READ: 0x01 };
import { SPAWN_AGES, SPAWN_K } from '../../sheet';

/** The spawn grid's first row age (s): the emitter backs it up to the trailing edge. */
const SPAWN_A0 = SPAWN_AGES[0];

const WG = 256;
const groups = (n: number) => Math.max(1, Math.ceil(n / WG));

export interface P4AParams {
    spacing: number;          // particle spacing d (m); h = 2d
    rho0: number;
    iterations: number;
    omega: number;
    cfmEpsilonRel: number;
    sCorrK: number;
    sCorrDq: number;
    xsphC: number;
    surfaceTensionK: number;
    gravity: number;
    maxAge: number;
}

export const DEFAULTS: P4AParams = {
    spacing: 0.005, rho0: 1000, iterations: 1, omega: 1.03, cfmEpsilonRel: 0.01, sCorrK: 0.03, sCorrDq: 0.3,
    xsphC: 0.066, surfaceTensionK: 0.4, gravity: 9.81, maxAge: 3,
};

/** Lattice calibration (Particles4All scene.js): the mass that puts a full lattice particle at ρ0,
 *  and the λ denominator of that particle (ε is relative to it). */
export function calibrate(d: number, rho0: number): { mass: number; denomRest: number } {
    const h = 2 * d, h2 = h * h;
    const poly6 = 315 / (64 * Math.PI * h ** 9), spiky = -45 / (Math.PI * h ** 6);
    let sum = 0;
    const g: number[][] = [];
    const n = 2;
    for (let i = -n; i <= n; i++) for (let j = -n; j <= n; j++) for (let k = -n; k <= n; k++) {
        const r2 = (i * i + j * j + k * k) * d * d;
        if (r2 >= h2) continue;
        sum += poly6 * (h2 - r2) ** 3;
        if (r2 > 1e-12) {
            const r = Math.sqrt(r2), s = (spiky * (h - r) ** 2) / r;
            g.push([s * i * d, s * j * d, s * k * d]);
        }
    }
    const mass = rho0 / sum;
    const vol = mass / rho0;
    let gs = [0, 0, 0], g2 = 0;
    for (const v of g) {
        const w = v.map((x) => x * vol);
        gs = gs.map((x, t) => x + w[t]);
        g2 += w[0] ** 2 + w[1] ** 2 + w[2] ** 2;
    }
    return { mass, denomRest: g2 + gs[0] ** 2 + gs[1] ** 2 + gs[2] ** 2 };
}

/** The spectral wake's height bound (m): a hull-borne wake stays well under it. */
export const WAKE_BOUND = 0.5;

/** The longest sub-step (s) of 5 mm particles: the surface tension is an explicit force, and above it the sheet starts to
 *  oscillate (`desk/scripts/spray_bench.py`; at 60 frames/s a sub-step is 1/240 s, also when a frame is a
 *  little late). It does not
 *  depend on the speed of the spray: the particles of a sheet move together. */
export const SUBSTEP_S = 1 / 200;
/** That of particles with the spacing `d` (m): time goes as the root of length (Froude), so a sheet of
 *  large particles moves as the small one. With the step of the small ones a correction, which goes as d,
 *  gave a speed that threw large particles out of the sheet. */
export const substepOf = (d: number): number => SUBSTEP_S * Math.sqrt(d / DEFAULTS.spacing);
export const substepsFor = (frameDt: number, d = DEFAULTS.spacing): number => Math.max(1, Math.ceil(frameDt / substepOf(d) - 1e-6));

/** The share of the density correction in a sub-step of `dt`: a correction Δ gives the speed Δ / dt, so in a
 *  very short step it threw the particles out. As a force it goes as dt². */
export const correctionShare = (dt: number, d = DEFAULTS.spacing): number => Math.min(1, (dt / substepOf(d)) ** 2);

/** The hash table's size for this frame: a power of two at least twice the live and new particles,
 *  between 4096 and the allocated `max`. Any size hashes correctly (a smaller table only collides
 *  more); sized to the ~10k live particles of 65k slots, the sort's clears and scans (every substep)
 *  and the neighbour lookups work on a small table instead of all 262k buckets. */
export function activeCells(live: number, nEmit: number, max: number): number {
    const want = 2 * Math.max(0, live + nEmit);
    let n = 4096;
    while (n < want && n < max) n *= 2;
    return Math.min(n, max);
}

/** Spawn grid nodes across the band (the sheet's). */
export const SPAWN_K_WGSL = SPAWN_K;
export const MAX_EMITTERS = 8;

/** GPU time per pass group (timestamp queries, read back asynchronously): average ms per frame,
 *  for profiling (`?fluidprof`). */
class PassProfiler {
    private readonly qs: any;
    private readonly resolve: GPUBuffer;
    private readonly read: GPUBuffer;
    private names: string[] = [];
    private pending = false;
    private readonly sums = new Map<string, number>();
    private frames = 0;
    constructor(dev: GPUDevice, private readonly count: number) {
        this.qs = dev.createQuerySet({ type: 'timestamp', count });
        this.resolve = dev.createBuffer({ size: count * 8, usage: GPUBufferUsage.QUERY_RESOLVE | GPUBufferUsage.COPY_SRC });
        this.read = dev.createBuffer({ size: count * 8, usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST });
    }
    begin(): void {
        this.names = [];
    }
    /** timestampWrites for a pass named `name` (undefined when full or a read-back is pending). */
    writes(name: string): any {
        if (this.pending || this.names.length * 2 + 2 > this.count) return undefined;
        const i = this.names.length * 2;
        this.names.push(name);
        return { querySet: this.qs, beginningOfPassWriteIndex: i, endOfPassWriteIndex: i + 1 };
    }
    end(enc: any): boolean {
        if (this.pending || this.names.length === 0) return false;
        enc.resolveQuerySet(this.qs, 0, this.names.length * 2, this.resolve, 0);
        enc.copyBufferToBuffer(this.resolve, 0, this.read, 0, this.names.length * 16);
        return true;
    }
    collect(): void {
        const names = this.names.slice();
        this.pending = true;
        this.read.mapAsync(GPUMapMode.READ).then(() => {
            const t = new BigInt64Array(this.read.getMappedRange());
            for (let k = 0; k < names.length; k++) this.sums.set(names[k], (this.sums.get(names[k]) ?? 0) + Number(t[2 * k + 1] - t[2 * k]) / 1e6);
            this.frames++;
            this.read.unmap();
            this.pending = false;
        }, () => { this.pending = false; });
    }
    /** Average GPU ms per profiled frame by pass group; resets the accumulation. */
    take(): Record<string, number> {
        const out: Record<string, number> = { frames: this.frames };
        for (const [k, v] of this.sums) out[k] = +(v / Math.max(1, this.frames)).toFixed(3);
        this.sums.clear();
        this.frames = 0;
        return out;
    }
    destroy(): void {
        this.qs.destroy?.();
        this.resolve.destroy();
        this.read.destroy();
    }
}

export class P4ASim {
    readonly cap: number;
    readonly nCells = 1 << 18;
    readonly params: P4AParams;
    readonly mass: number;
    /** The water (kg) that a landing particle gives to the wave solver and to the trail: its area of a layer
     *  as thick as that of the small particles. The sheet has two layers at each spacing, so with its own
     *  mass a large particle gave the water of a sheet that is too thick. */
    readonly landingMass: number;
    private readonly denomRest: number;
    private readonly dev: GPUDevice;
    private readonly buf: Record<string, GPUBuffer> = {};
    private readonly pipe: Record<string, GPUComputePipeline> = {};
    private g: Record<string, GPUBindGroup> = {};
    private readonly uni: GPUBuffer;
    private readonly uniF = new Float32Array(100);  // Params: 7 vec4 + hullMap + 2 mat4 + shift + extra + 3 wave + 2 wake + 2 wake bands
    private readonly uniU = new Uint32Array(this.uniF.buffer);
    private parity = 0;
    private tick = 0;
    /** This frame's hash table size (activeCells) and the last frame's (its live count's slot). */
    private cells = 1 << 18;
    private prevCells = 1 << 18;
    lastSubsteps = 0;
    /** Per-pass GPU profiling (null unless asked for and supported). */
    readonly prof: PassProfiler | null = null;
    /** Live particles at the last sort (read back asynchronously, a frame or two late). */
    liveCount = 0;
    private readonly liveRead: GPUBuffer;
    private livePending = false;

    constructor(device: GPUDevice, cap: number, params: Partial<P4AParams> = {}, profile = false) {
        this.dev = device;
        if (profile && device.features?.has('timestamp-query')) this.prof = new PassProfiler(device, 256);
        this.cap = cap;
        this.params = { ...DEFAULTS, ...params };
        const cal = calibrate(this.params.spacing, this.params.rho0);
        this.mass = cal.mass;
        this.landingMass = (cal.mass * DEFAULTS.spacing) / this.params.spacing;
        this.denomRest = cal.denomRest;
        const make = (name: string, src: string) => {
            const module = device.createShaderModule({ code: S.prelude + src.replace(/SPAWN_K/g, `${SPAWN_K_WGSL}u`).replace(/SPAWN_A0/g, `${SPAWN_A0.toFixed(6)}`)
                .replace(/ANISO_RISO/g, `${(0.65 * this.params.spacing).toFixed(6)}`).replace(/ANISO_LAMBDA/g, '0.9').replace(/ANISO_KR/g, '3.23')
                .replace(/ANISO_STRETCH/g, '2.0').replace(/ANISO_MINEXT/g, '0.25').replace(/ANISO_NEPS/g, '25.0'), label: `p4a-${name}` });
            this.pipe[name] = device.createComputePipeline({ label: `p4a-${name}`, layout: 'auto', compute: { module, entryPoint: 'main' } });
        };
        make('predict', S.predictWGSL); make('count', S.countWGSL); make('scanBlock', S.scanBlockWGSL);
        make('scanBlocks', S.scanBlocksWGSL); make('scanAdd', S.scanAddWGSL); make('scatterSlot', S.scatterSlotWGSL);
        make('scatterMove', S.scatterMoveWGSL); make('lambda', S.lambdaWGSL); make('delta', S.deltaWGSL);
        make('velFromPos', S.velFromPosWGSL); make('xsphTension', S.xsphTensionWGSL);
        make('finalize', S.finalizeWGSL); make('emit', S.emitWGSL);
        make('shift', S.shiftWGSL); make('aniso', S.anisoWGSL);
        const ST = GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC | GPUBufferUsage.COPY_DST;
        const alloc = (name: string, bytes: number) => (this.buf[name] = device.createBuffer({ label: `p4a-${name}`, size: Math.max(16, bytes), usage: ST }));
        for (const s of ['A', 'B']) {
            alloc('pos' + s, cap * 16); alloc('vel' + s, cap * 16); alloc('pred' + s, cap * 16);
        }
        alloc('lambda', cap * 4); alloc('density', cap * 4); alloc('slot', cap * 4); alloc('corr', cap * 16);
        alloc('normal', cap * 16); alloc('smooth', cap * 16); alloc('gmat', cap * 32); alloc('push', cap * 16);
        alloc('cellCount', (this.nCells + 2) * 4); alloc('cellStart', (this.nCells + 3) * 4);
        alloc('blockSum', (Math.ceil((this.nCells + 2) / WG) + 2) * 4); alloc('cursor', (this.nCells + 2) * 4);
        alloc('spawn', MAX_EMITTERS * 2 * SPAWN_K_WGSL * 2 * 16);
        alloc('emitters', MAX_EMITTERS * 16);
        alloc('dummySea', 16);
        // Placeholders for the wake's deposit buffers until they exist (never written while off).
        alloc('dummyA', 16); alloc('dummyB', 16); alloc('dummyC', 16); alloc('dummyD', 16); alloc('dummyE', 16);
        alloc('hull', 160 * 160 * 8);
        this.uni = device.createBuffer({ size: this.uniF.byteLength, usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST });
        this.liveRead = device.createBuffer({ size: 4, usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST });
        this.buildBindGroups();
    }

    private bg(name: string, buffers: GPUBuffer[]): GPUBindGroup {
        const entries: GPUBindGroupEntry[] = [{ binding: 0, resource: { buffer: this.uni } }];
        buffers.forEach((b, i) => entries.push({ binding: i + 1, resource: { buffer: b } }));
        return this.dev.createBindGroup({ layout: this.pipe[name].getBindGroupLayout(0), entries });
    }

    private buildBindGroups(): void {
        const B = this.buf, g: Record<string, GPUBindGroup> = {};
        for (let par = 0; par < 2; par++) {
            const s = par === 0 ? 'A' : 'B', o = par === 0 ? 'B' : 'A';
            g[`predict${par}`] = this.bg('predict', [B['pos' + s], B['vel' + s], B['pred' + s]]);
            g[`count${par}`] = this.bg('count', [B['pred' + s], B.cellCount]);
            g[`scatterSlot${par}`] = this.bg('scatterSlot', [B['pred' + s], B.cellStart, B.cursor, B.slot]);
            g[`scatterMove${par}`] = this.bg('scatterMove', [B.slot, B['pos' + s], B['vel' + s], B['pred' + s], B['pos' + o], B['vel' + o], B['pred' + o]]);
            g[`velFromPos${par}`] = this.bg('velFromPos', [B['pos' + s], B['vel' + s], B['pred' + s], B.push]);
            g[`xsphTension${par}`] = this.bg('xsphTension', [B['pred' + s], B['vel' + s], B.density, B.corr, B.normal, B.cellStart]);
            g[`finalize${par}`] = this.bg('finalize', [B['pos' + s], B['vel' + s], B['pred' + s], B.corr, this.sea ?? B.dummySea, this.bubbleDep ?? B.dummyA, this.rippleDep ?? B.dummyB, this.wakeEtaB ?? B.dummyC, this.wakeEtaS ?? B.dummyD, this.splashDep ?? B.dummyE]);
            g[`emit${par}`] = this.bg('emit', [B['pos' + s], B['vel' + s], B.cellStart, B.spawn, B.emitters]);
            g[`shift${par}`] = this.bg('shift', [B['pos' + s]]);
            g[`aniso${par}`] = this.bg('aniso', [B['pos' + s], B.smooth, B.cellStart, B.gmat]);
            for (let pp = 0; pp < 2; pp++) {
                const ps = pp === 0 ? 'A' : 'B', po = pp === 0 ? 'B' : 'A';
                g[`lambda${pp}`] = this.bg('lambda', [B['pred' + ps], B.lambda, B.density, B.cellStart, B.normal]);
                g[`delta${par}${pp}`] = this.bg('delta', [B['pred' + ps], B['pred' + po], B.lambda, B.cellStart, B['pos' + s], B.hull, B.push]);
            }
        }
        g.scanBlock = this.bg('scanBlock', [B.cellCount, B.cellStart, B.blockSum]);
        g.scanBlocks = this.bg('scanBlocks', [B.blockSum]);
        g.scanAdd = this.bg('scanAdd', [B.cellStart, B.blockSum]);
        this.g = g;
    }

    private clearing = false;
    /** Every particle removed at the next step. */
    clear(): void {
        this.clearing = true;
        this.liveCount = 0;
    }

    /** The hull height map (hullMap.ts data: bottom, top per cell) or null. */
    setHull(data: Float32Array | null, x0 = 0, z0 = 0, cell = 1): void {
        this.hull = data ? { x0, z0, cell } : null;
        if (data) this.dev.queue.writeBuffer(this.buf.hull, 0, data);
    }
    private hull: { x0: number; z0: number; cell: number } | null = null;
    private toBoat = new Float32Array(16);
    private toWorld = new Float32Array(16);
    /** Map-frame ↔ anchor-relative world matrices (column-major, three's Matrix4.elements). */
    setHullPose(toBoat: ArrayLike<number>, toWorld: ArrayLike<number>): void {
        this.toBoat.set(toBoat);
        this.toWorld.set(toWorld);
    }

    private nEmitters = 0;
    private readonly wake = new Float32Array(8);
    private bubbleDep: GPUBuffer | null = null;
    private rippleDep: GPUBuffer | null = null;
    /** The wake grid's landing deposit buffers (three's atomics) and parameters; off when null. */
    setWake(bubbles: GPUBuffer | null, ripple: GPUBuffer | null, dx: number, n: number, bubblesPer: number, ripplePer: number): void {
        const on = !!bubbles && !!ripple;
        this.wake.set([dx, n, on ? 1 : 0, bubblesPer, ripplePer, 0, 0, 0]);
        if (on && (bubbles !== this.bubbleDep || ripple !== this.rippleDep)) {
            this.bubbleDep = bubbles;
            this.rippleDep = ripple;
            this.buildBindGroups();
        }
    }
    private splashDep: GPUBuffer | null = null;
    /** The strut band's splash-momentum deposits (three's atomic buffer); null: none. */
    setSplash(buffer: GPUBuffer | null): void {
        if (buffer === this.splashDep) return;
        this.splashDep = buffer;
        this.buildBindGroups();
    }
    private wakeEtaB: GPUBuffer | null = null;
    private wakeEtaS: GPUBuffer | null = null;
    private readonly wakeH = new Float32Array(8);
    /** The spectral wake's η buffers (broad, strut; three's storage buffers) and their slots (per band:
     *  origin − anchor x, z, dx, N; N = 0 when absent): the spray lands on sea + wake. */
    setWakeHeights(buffers: (GPUBuffer | null)[], slots: Float32Array): void {
        this.wakeH.set(slots);
        const b = buffers[0] ?? null, st = buffers[1] ?? null;
        if (b !== this.wakeEtaB || st !== this.wakeEtaS) {
            this.wakeEtaB = b;
            this.wakeEtaS = st;
            this.buildBindGroups();
        }
    }
    private readonly wave = new Float32Array(12);
    private sea: GPUBuffer | null = null;
    /** The sea (surface.ts): the buffer of its grid, whose tail takes the `direct` components (vec4), and its
     *  uniforms: fadeRadius, height bound, vessel x, z, anchor x, z; the grid's side (0: none), cell and
     *  first node from the vessel. */
    setWave(sea: GPUBuffer, direct: Float32Array, w: { fade: number; bound: number; direct: number; cx: number; cz: number; ax: number; az: number; side: number; cell: number; firstX: number; firstZ: number }): void {
        if (w.direct > 0) this.dev.queue.writeBuffer(sea, 4 * DIRECT_AT, direct, 0, 4 * w.direct);
        this.wave.set([0, w.fade, w.bound, w.direct, w.cx, w.cz, w.ax, w.az, w.side, w.cell, w.firstX, w.firstZ]);
        if (sea === this.sea) return;
        this.sea = sea;
        this.buildBindGroups();
    }
    private upload(dt: number, frameDt: number, nEmit: number, shift: number[]): void {
        const p = this.params, F = this.uniF, U = this.uniU;
        const d = p.spacing, h = 2 * d;
        const poly6 = 315 / (64 * Math.PI * h ** 9);
        F.fill(0);
        F[0] = dt; F[1] = h; F[2] = h * h; F[3] = poly6;
        F[4] = -45 / (Math.PI * h ** 6); F[5] = p.gravity; F[6] = this.mass; F[7] = p.rho0;
        F[8] = 1 / p.rho0; F[9] = Math.max(1e-9, p.cfmEpsilonRel * this.denomRest); F[10] = p.xsphC; F[11] = p.omega;
        F[12] = dt > 0 ? 1 / dt : 0; F[13] = this.mass / p.rho0; F[14] = p.surfaceTensionK; F[15] = 32 / (Math.PI * h ** 9);
        F[16] = h ** 6 / 64; F[17] = this.landingMass; F[18] = p.maxAge; F[19] = frameDt;
        U[20] = this.cap; U[21] = this.cells; U[22] = nEmit; U[23] = this.tick;
        const rq = p.sCorrDq * h, wq = poly6 * (h * h - rq * rq) ** 3;
        F[24] = p.sCorrK / (this.denomRest * Math.max(1, p.iterations)); F[25] = wq > 0 ? 1 / wq : 0; F[26] = d; F[27] = this.hull ? 1 : 0;
        F[28] = this.hull?.x0 ?? 0; F[29] = this.hull?.z0 ?? 0; F[30] = this.hull?.cell ?? 1; F[31] = 160;
        F.set(this.toBoat, 32);
        F.set(this.toWorld, 48);
        F[64] = shift[0]; F[65] = shift[1]; F[66] = shift[2]; F[67] = correctionShare(dt, d); F[69] = this.nEmitters; F[70] = this.prevCells;
        F.set(this.wave, 72);
        if (this.wakeH[3] > 0 || this.wakeH[7] > 0) F[74] += WAKE_BOUND;   // wave0.z: the wake raises the bound
        F.set(this.wake, 84);
        F.set(this.wakeH, 92);
        this.dev.queue.writeBuffer(this.uni, 0, F);
    }

    /** One frame: shift by `shift` (re-anchoring), emit `nEmit` particles from `spawn` (per emitter
     *  SPAWN_K nodes: position, velocity — anchor-relative; the side-1 slot 0 holds the strut velocity)
     *  by the emitter table (start, columns, rows, layers), sub-step, then copy the
     *  smoothed centres / ellipsoid matrices into `outPos` / `outG` (three's storage buffers, when ready). */
    step(frameDt: number, spawn: Float32Array | null, nEmit: number,
        shift: number[] | null, outPos?: GPUBuffer, outG?: GPUBuffer, emitters?: Uint32Array, nEmitters = 0): void {
        this.nEmitters = nEmitters;
        if (emitters && nEmitters > 0) this.dev.queue.writeBuffer(this.buf.emitters, 0, emitters);
        const dev = this.dev, p = this.params;
        const enc = dev.createCommandEncoder();
        if (this.clearing) {
            this.clearing = false;
            for (const k of ['posA', 'posB', 'predA', 'predB', 'cellStart']) enc.clearBuffer(this.buf[k]);
        }
        const run = (pass: GPUComputePassEncoder, name: string, bind: string, n: number) => {
            pass.setPipeline(this.pipe[name]);
            pass.setBindGroup(0, this.g[bind]);
            pass.dispatchWorkgroups(n);
        };
        const nG = groups(this.cap);
        this.prevCells = this.cells;
        this.cells = activeCells(this.liveCount, spawn ? nEmit : 0, this.nCells);
        const nC = this.cells;
        const sub = substepsFor(frameDt, p.spacing);
        this.lastSubsteps = sub;
        const dt = frameDt / sub;
        this.tick++;
        this.upload(dt, frameDt, spawn ? nEmit : 0, shift ?? [0, 0, 0]);
        if (spawn) dev.queue.writeBuffer(this.buf.spawn, 0, spawn);
        this.prof?.begin();
        const desc = (name: string): any => { const w = this.prof?.writes(name); return w ? { timestampWrites: w } : undefined; };
        {
            const pass = enc.beginComputePass(desc('emit'));
            if (shift) run(pass, 'shift', `shift${this.parity}`, nG);
            if (spawn && nEmit > 0) run(pass, 'emit', `emit${this.parity}`, groups(nEmit));
            pass.end();
        }
        for (let s = 0; s < sub; s++) {
            const par = this.parity;
            let pass = enc.beginComputePass(desc('predict'));
            run(pass, 'predict', `predict${par}`, nG);
            pass.end();
            enc.clearBuffer(this.buf.cellCount, 0, (nC + 2) * 4);
            enc.clearBuffer(this.buf.cursor, 0, (nC + 2) * 4);
            pass = enc.beginComputePass(desc('sort'));
            run(pass, 'count', `count${par}`, nG);
            run(pass, 'scanBlock', 'scanBlock', groups(nC + 1));
            run(pass, 'scanBlocks', 'scanBlocks', 1);
            run(pass, 'scanAdd', 'scanAdd', groups(nC + 2));
            run(pass, 'scatterSlot', `scatterSlot${par}`, nG);
            run(pass, 'scatterMove', `scatterMove${par}`, nG);
            pass.end();
            this.parity ^= 1;
            const par2 = this.parity;
            let pp = par2;                                  // predicted positions live in pred[par2]
            for (let it = 0; it < Math.max(1, p.iterations); it++) {
                pass = enc.beginComputePass(desc('solve'));
                run(pass, 'lambda', `lambda${pp}`, nG);
                run(pass, 'delta', `delta${par2}${pp}`, nG);
                pass.end();
                pp ^= 1;
            }
            if (pp !== par2) {
                const a = pp === 0 ? 'A' : 'B', b = par2 === 0 ? 'A' : 'B';
                enc.copyBufferToBuffer(this.buf['pred' + a], 0, this.buf['pred' + b], 0, this.cap * 16);
            }
            pass = enc.beginComputePass(desc('finish'));
            for (const k of ['velFromPos', 'xsphTension', 'finalize']) run(pass, k, `${k}${par2}`, nG);
            pass.end();
        }
        {
            const pass = enc.beginComputePass(desc('aniso'));
            run(pass, 'aniso', `aniso${this.parity}`, nG);
            pass.end();
        }
        if (outPos) enc.copyBufferToBuffer(this.buf.smooth, 0, outPos, 0, this.cap * 16);
        if (outG) enc.copyBufferToBuffer(this.buf.gmat, 0, outG, 0, this.cap * 32);
        // The live count (the dead bucket's start after the last sort), read back without stalling.
        const read = !this.livePending;
        if (read) enc.copyBufferToBuffer(this.buf.cellStart, nC * 4, this.liveRead, 0, 4);
        const profiled = this.prof?.end(enc) ?? false;
        dev.queue.submit([enc.finish()]);
        if (profiled) this.prof!.collect();
        if (read) {
            this.livePending = true;
            this.liveRead.mapAsync(GPUMapMode.READ).then(() => {
                this.liveCount = new Uint32Array(this.liveRead.getMappedRange())[0];
                this.liveRead.unmap();
                this.livePending = false;
            }, () => { this.livePending = false; });
        }
    }

    dispose(): void {
        for (const b of Object.values(this.buf)) b.destroy();
        this.uni.destroy();
        this.liveRead.destroy();
        this.prof?.destroy();
    }
}
