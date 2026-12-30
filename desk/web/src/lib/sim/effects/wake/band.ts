// One spectral wake band on the GPU (TSL compute): the state (η̂, φ̂) per mode in centred order in a
// storage buffer; per frame [the hull's pressure raster, forward-FFT'd, while hull-borne] → one
// advance kernel over the modes (the mode computed inline; the elements' analytic spectra, sorted by
// depth and cut at k·h > CULL_KH; the frame's origin shift; n substeps of half kick (the swept kick:
// sinc(k·v·h/2)) → exact rotation → half kick → damping; k = 0 and the Nyquist row / column held at 0)
// → the sponge (η + iφ to space, the spray's landing impulses φ −= I/ρ, × mask^{n/3}, back, unpacked)
// → the output inverse FFT of the packed pairs ((1 − kx)·η̂ → η + i∂η/∂x, i·(kz + |k|)·η̂ → ∂η/∂z +
// i·fold) into the band's texture and the spray's η buffer. Mirrors reference.ts (tested there).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector2, Vector4 } from 'three';
import type { StorageTexture, WebGPURenderer } from 'three/webgpu';
import {
    Break, Fn, If, Loop, abs, attributeArray, clamp, cos, exp, float, floor, instanceIndex, instancedArray, int, max,
    min, select, sin, sqrt, tanh, textureStore, uint, uniform, uniformArray, uvec2, vec2, vec4,
} from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { bandTexture } from '$lib/sim/effects/waterHooks';
import {
    CULL_KH, G, GAMMA0, GAMMA_HIGH, MAX_ELEMENTS, MAX_SUBSTEPS, RHO, SIGMA_MIN, SIGMA_TENSION, SPLIT_K0, SPLIT_K1, SPONGE_BETA_BROAD,
    SPONGE_BETA_STRUT, SPONGE_RING, SUBSTEP_LENGTH, spongeBetaPerFrame,
} from './params';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import { laneField, type FftLike, type Lanes } from './fft';
import { plainU32View } from '$lib/sim/effects/storageViews';

export interface BandSpec { n: number; dx: number; split: 'broad' | 'strut'; ahead: number }

const BROAD: BandSpec = { n: 256, dx: 1, split: 'broad', ahead: 0.25 };
const strutBand = (n: number, dx: number): BandSpec => ({ n, dx, split: 'strut', ahead: 0.25 });
/** Medium's strut band (the performance gate may drop it to 512² at 4 cm). */
export const MEDIUM_STRUT: BandSpec = strutBand(1024, 0.02);

/** What the device allows: its granted workgroup storage, and whether the workgroup FFT passed its self-test. */
export interface BandCaps { workgroupStorage: number; workgroupFFT: boolean }

/** The bands per quality: Medium and High 1024² at 2 cm; the fallback (GlobalFFT) keeps the sizes it
 *  was costed at. `strut`: a grid chosen in the Graphics panel (Medium and High; 2048² needs 32 KB of
 *  workgroup storage). */
export function bandsFor(q: QualityLevel, caps: BandCaps, strut?: 1024 | 2048): BandSpec[] {
    if (q === 'low') return [BROAD];
    if (!caps.workgroupFFT) return [BROAD, q === 'high' ? strutBand(512, 0.04) : strutBand(256, 0.06)];
    // High = Medium's 1024² at 2 cm by default (the user's gate choice: 2048² looked the same for ≈ 3.8 ms
    // more); 2048² stays a Graphics-panel choice where 32 KB of workgroup storage is granted.
    const n = strut ?? MEDIUM_STRUT.n;
    if (n === 2048) return [BROAD, caps.workgroupStorage >= 32768 ? strutBand(2048, 0.02) : strutBand(1024, 0.02)];
    return [BROAD, strut ? strutBand(strut, 0.02) : MEDIUM_STRUT];
}

/** The forcing floor: the strut band's cell (both bands see the same σ), SIGMA_MIN without one. */
export const sigmaFloor = (specs: readonly BandSpec[]): number => specs.find((s) => s.split === 'strut')?.dx ?? SIGMA_MIN;

/** Substeps: the elements advance at most SUBSTEP_LENGTH (or half the band's cell) per substep, 1…4. */
export const substepsFor = (speed: number, dt: number, dx: number): number =>
    Math.min(MAX_SUBSTEPS, Math.max(1, Math.ceil((Math.max(speed, 0) * dt) / Math.max(SUBSTEP_LENGTH, dx / 2))));

/** The band's cell-0 corner (f64): the boat `ahead` of the box's forward edge along (fx, fz). */
export function bandOrigin(bx: number, bz: number, fx: number, fz: number, spec: BandSpec): [number, number] {
    const L = spec.n * spec.dx, back = (0.5 - spec.ahead) * L;
    return [bx - fx * back - L / 2, bz - fz * back - L / 2];
}

/** The box's forward direction eased toward the velocity (τ s), toward 0 below 0.5 m/s. */
export function smoothForward(prev: [number, number], vx: number, vz: number, dt: number, tau = 2): [number, number] {
    const v = Math.hypot(vx, vz), a = 1 - Math.exp(-dt / tau);
    const tx = v > 0.5 ? vx / v : 0, tz = v > 0.5 ? vz / v : 0;
    return [prev[0] + (tx - prev[0]) * a, prev[1] + (tz - prev[1]) * a];
}

/** Mode (q, m) of an n² band (centred order): kx, kz, K = k·tanh(k·d), ω = √(K·(g + σk²/ρ)). */
export function modeAt(q: number, m: number, n: number, dx: number, depth: number): [number, number, number, number] {
    const L = n * dx, c = n >> 1;
    const kx = ((q - c) * 2 * Math.PI) / L, kz = ((m - c) * 2 * Math.PI) / L, k = Math.hypot(kx, kz);
    const K = k * (Number.isFinite(depth) ? Math.tanh(k * depth) : 1);
    return [kx, kz, K, Math.sqrt(K * (G + (SIGMA_TENSION * k * k) / RHO))];
}

/** vec4 per mode (centred order): modeAt's kx, kz, K, ω. */
export function modeTable(n: number, dx: number, depth: number): Float32Array {
    const out = new Float32Array(n * n * 4);
    for (let m = 0; m < n; m++) for (let q = 0; q < n; q++) out.set(modeAt(q, m, n, dx, depth), 4 * (q + m * n));
    return out;
}

export interface HullInput {
    data: Float32Array; x0: number; z0: number; cell: number;
    /** Band-relative → map frame, and back (f64-built on the CPU: the origin folded in). */
    toMap: Matrix4; fromMap: Matrix4;
    /** The band origin (world, for the sea sample; f32 is enough at 1 m wave scales). */
    originX: number; originZ: number;
}

export interface BandFrame {
    dt: number; substeps: number;
    /** The origin's move since last frame (m). */
    shift: [number, number];
    /** The vessel's velocity (m/s, world x/z): the elements' drift within the frame. */
    velocity: [number, number];
    elements: Float32Array; count: number;
    depth: number;
    hull: HullInput | null;
    /** The spray's landing momentum (the strut band's splash buffer) forces this frame. */
    splash: boolean;
}

/** The complex lanes of a band's transforms: the strut band's carry η + iφ (or the hull's pressure) alone;
 *  the broad band's output has a second (its slopes and fold). */
export const lanesOf = (split: BandSpec['split']): Lanes => (split === 'strut' ? 1 : 2);

/** The strut band's sponge (its inverse transform → mask → back) goes all the way back every
 *  SPONGE_FRAMES frames, its damping covering every substep since: the waves reach a few cm further into
 *  the ring meanwhile; the splash impulses wait (they accumulate) — the look, not the physics. */
export const SPONGE_FRAMES = 2;

type BandKernel = 'pressureRaster' | 'fftFwd' | 'pressureStore' | 'advance' | 'fftInv' | 'mask' | 'unpack' | 'packOut' | 'writeOut' | 'outSpace';

/** One frame's kernels. The broad band: the exact path (its fold breaks into foam: trail/sources
 *  breaksFrom). The strut band: its output straight from the sponge's inverse transform — η exact, its
 *  slopes by 4th-order differences, no fold (it feeds nothing) — one FFT instead of a third, and the
 *  sponge's way back only when due. */
export function bandSchedule(split: 'broad' | 'strut', hull: boolean, sponge: boolean): BandKernel[] {
    const head: BandKernel[] = hull ? ['pressureRaster', 'fftFwd', 'pressureStore'] : [];
    if (split === 'broad') return [...head, 'advance', 'fftInv', 'mask', 'fftFwd', 'unpack', 'packOut', 'fftInv', 'writeOut'];
    return [...head, 'advance', 'fftInv', 'outSpace', ...(sponge ? (['mask', 'fftFwd', 'unpack'] as BandKernel[]) : [])];
}

/** When the strut band's sponge is due, and the substeps its damping covers. */
export class SpongeClock {
    private frames = 0;
    private sub = 0;
    tick(substeps: number): { due: boolean; substeps: number } {
        this.frames++;
        this.sub += substeps;
        if (this.frames < SPONGE_FRAMES) return { due: false, substeps: 0 };
        const covered = this.sub;
        this.frames = 0;
        this.sub = 0;
        return { due: true, substeps: covered };
    }
}

export class GpuBand {
    /** The band's (η, ∂η/∂x, ∂η/∂z, fold) texture, n² (the owner puts it in its slot). */
    readonly texture: StorageTexture;
    readonly etaBuffer: any;
    /** The spray's landing momentum per cell (u32 × 10⁶ N·s), applied and cleared by each frame's sponge. */
    readonly splashBuffer: any;
    private readonly state: any;
    private readonly hullSpec: any;
    private readonly fbuf: any;
    private readonly fscr: any;
    private readonly hullMap: any;
    private readonly out: any;
    private readonly u: any;
    private readonly k: Record<string, any>;
    private readonly fftInv: any[];
    private readonly fftFwd: any[];
    /** The last frame stepped (the ?wakeprof benchmark replays it). */
    lastFrame: BandFrame | null = null;
    private readonly spongeClock = new SpongeClock();
    /** The strut band's sponge this frame (step decides; frameKernels replays it for the benchmark). */
    private sponge: { due: boolean; substeps: number } = { due: true, substeps: 1 };
    /** The exact path for a strut band too (the output's third FFT, the sponge every frame): a reference. */
    private readonly exact: boolean;
    private readonly lanes: Lanes;

    constructor(readonly spec: BandSpec, fft: FftLike, options: { exactOutput?: boolean } = {}) {
        this.exact = options.exactOutput === true;
        this.lanes = fft.lanes;
        if (fft.lanes < (this.exact ? 2 : lanesOf(spec.split))) throw new Error(`the ${spec.split} band's output needs two lanes`);
        const { n, dx } = spec, NN = n * n, L = n * dx;
        this.state = attributeArray(NN, 'vec4');
        this.hullSpec = attributeArray(NN, 'vec2');
        this.fbuf = laneField(n, fft.lanes);
        this.fscr = fft.needsScratch ? laneField(n, fft.lanes) : null;
        this.etaBuffer = attributeArray(NN, 'float');
        this.splashBuffer = instancedArray(NN, 'uint').toAtomic();
        this.hullMap = attributeArray(160 * 160, 'vec2');
        this.out = attributeArray(8, 'float');
        this.u = {
            kmax: uniform(Math.PI / dx), area: uniform(L * L), invNN: uniform(1 / NN),
            strut: uniform(spec.split === 'strut' ? 1 : 0),
            depth: uniform(1e4), finiteDepth: uniform(0),
            nEl: uniform(0, 'int'),
            el: uniformArray(Array.from({ length: 2 * MAX_ELEMENTS }, () => new Vector4()), 'vec4'),
            h: uniform(0), dtFrame: uniform(0), nSub: uniform(1, 'int'),
            vel: uniform(new Vector2()), shift: uniform(new Vector2()),
            hullOn: uniform(0), splashOn: uniform(0), spongeBeta: uniform(0), spongeBetaOut: uniform(0),
            toMap: uniform(new Matrix4()), fromMap: uniform(new Matrix4()),
            hullGrid: uniform(new Vector4()), origin: uniform(new Vector2()),
            nPts: uniform(0, 'int'), pts: uniformArray(Array.from({ length: 8 }, () => new Vector2()), 'vec2'),
        };
        this.fftInv = fft.build(this.fbuf, this.fscr, true);
        this.fftFwd = fft.build(this.fbuf, this.fscr, false);
        this.texture = bandTexture(n);
        this.k = this.kernels();
    }

    private kernels(): Record<string, any> {
        const texture = this.texture;
        const { n, dx } = this.spec, NN = n * n, u = this.u;
        const two = this.lanes === 2;
        /** A field's element with its first lane at (re, im). */
        const lane1 = (re: any, im: any): any => (two ? vec4(re, im, 0, 0) : vec2(re, im));
        const S = this.state, H = this.hullSpec, B = this.fbuf, E = this.etaBuffer;
        const cxz = (id: any) => [id.mod(uint(n)), id.div(uint(n))];
        // A rotation's cos and sin once (both operands of a pair rotate by the same angle: rotPair).
        const rotCS = (z: any, c: any, s: any) => vec2(z.x.mul(c).sub(z.y.mul(s)), z.x.mul(s).add(z.y.mul(c)));
        const rotPair = (a: any, b: any, ph: any): [any, any] => {
            const c = cos(ph).toVar(), s = sin(ph).toVar();
            return [rotCS(a, c, s), rotCS(b, c, s)];
        };
        const weight = (k: any) => {
            const t = clamp(k.sub(SPLIT_K0).div(SPLIT_K1 - SPLIT_K0), 0, 1);
            const strut = t.mul(t).mul(float(3).sub(t.mul(2)));
            return select(u.strut.greaterThan(0.5), strut, float(1).sub(strut));
        };
        const L = n * dx, TWO_PI_L = (2 * Math.PI) / L, half = n / 2;
        /** The mode at index i (as modeAt): kx, kz, k, K = k·tanh(k·d), ω = √(K·(g + σk²/ρ)). */
        const modeOf = (i: any) => {
            const [x, z] = cxz(i);
            const kx: any = float(int(x).sub(half)).mul(TWO_PI_L), kz: any = float(int(z).sub(half)).mul(TWO_PI_L);
            const k: any = sqrt(kx.mul(kx).add(kz.mul(kz)));
            const K: any = select(u.finiteDepth.greaterThan(0.5), k.mul(tanh(min(k.mul(u.depth), 20))), k);
            const w: any = sqrt(K.mul(float(G).add(k.mul(k).mul(SIGMA_TENSION / RHO))));
            return { x, z, kx, kz, k, K, w };
        };

        // Per frame, per mode: the forcing (elements + hull, split-weighted, per unit area), the frame's
        // origin shift, then n substeps (swept half kick → rotation → half kick → damping).
        const advance = Fn(() => {
            const i = instanceIndex, { x, z, kx, kz, k, K, w } = modeOf(i);
            const p = vec2(0, 0).toVar(), q = vec2(0, 0).toVar();
            Loop({ start: int(0), end: u.nEl, condition: '<' }, ({ i: j }: any) => {
                const a: any = u.el.element(j.mul(2)), b: any = u.el.element(j.mul(2).add(1));
                If(k.mul(a.z).greaterThan(CULL_KH), () => { Break(); });        // sorted by depth: the rest are deeper
                const att = k.mul(a.z).add(k.mul(k).mul(a.w).mul(a.w).mul(0.5));
                If(att.lessThan(20), () => {
                    const amp: any = exp(att.negate()), ph: any = kx.mul(a.x).add(kz.mul(a.y)).negate();
                    const c = vec2(cos(ph), sin(ph)).mul(amp);
                    p.addAssign(c.mul(b.x));
                    q.addAssign(c.mul(b.y));
                });
            });
            const wgt = weight(k).div(u.area);
            // The hull's pressure spectrum only while hull-borne (a uniform branch: no 8 B/mode read foilborne).
            If(u.hullOn.greaterThan(0.5), () => { p.addAssign((H.element(i) as any).mul(u.area)); });
            const P0 = p.mul(wgt), Q0 = q.mul(wgt);
            // The swept kick: a source moving at v, averaged over the substep — sinc(k·v·h/2) (1 at rest).
            const kv: any = kx.mul(u.vel.x).add(kz.mul(u.vel.y));
            const sx: any = kv.mul(u.h).mul(0.5);
            const sweep: any = select(abs(sx).lessThan(1e-4), float(1), (sin(sx) as any).div(sx));
            const sph = kx.mul(u.shift.x).add(kz.mul(u.shift.y));
            const st: any = S.element(i);
            const [eta0, phi0] = rotPair(st.xy, st.zw, sph);
            const eta = eta0.toVar(), phi = phi0.toVar();
            const c: any = cos(w.mul(u.h)), s: any = sin(w.mul(u.h)), a: any = K.div(max(w, 1e-12)), hk: any = u.h.mul(0.5);
            const damp: any = exp(float(GAMMA0).add(float(GAMMA_HIGH).mul(k.div(u.kmax).pow(4))).mul(u.h).negate());
            Loop({ start: int(0), end: u.nSub, condition: '<' }, ({ i: sI }: any) => {
                // The elements sit at their frame-end positions: at substep s they are (τ_s − dt)·v back.
                const dph = kv.mul(float(sI).add(0.5).mul(u.h).sub(u.dtFrame)).negate();
                const [Pr, Qr] = rotPair(P0, Q0, dph);
                const Pk = Pr.mul(sweep), Qk = Qr.mul(sweep);
                const e1 = eta.add(Qk.mul(hk)), p1 = phi.sub(Pk.mul(hk.div(RHO)));
                const e2 = e1.mul(c).add(p1.mul(a.mul(s))), p2 = p1.mul(c).sub(e1.mul(s.div(max(a, 1e-12))));
                eta.assign(e2.add(Qk.mul(hk)).mul(damp));
                phi.assign(p2.sub(Pk.mul(hk.div(RHO))).mul(damp));
            });
            const zero = k.lessThan(1e-9).or(x.equal(0)).or(z.equal(0));   // k = 0, the Nyquist row / column
            const st2: any = select(zero, vec4(0), vec4(eta, phi));
            S.element(i).assign(st2);
            // The sponge's input, packed here (no second read of the state): Z = η̂ + iφ̂.
            B.element(i).assign(lane1(st2.x.sub(st2.w), st2.y.add(st2.z)));
        })().compute(NN);

        // Sponge: Z (packed by advance) → space → the splash → × mask → back → unpack (1/N²).
        const splash: any = plainU32View(this.splashBuffer);
        // The sponge's profile along one axis: e^{−β·sr²} in the ring (as reference.ts).
        const maskAt = (c: any, beta: any) => {
            const uu = float(c).div(n), d = min(uu, float(1).sub(uu)), sr = max(float(0), float(1).sub(d.div(SPONGE_RING)));
            return exp(sr.mul(sr).mul(beta.negate()));
        };
        const mask = Fn(() => {
            const i = instanceIndex, [x, z] = cxz(i);
            const f = (c: any) => maskAt(c, u.spongeBeta);
            // The spray's landing impulses (N·s per cell): φ −= I/ρ in space, before the mask; only the
            // cells holding a deposit are cleared (most hold none). Plain loads and stores
            // (storageViews.ts): the spray's atomic adds ran in an earlier dispatch.
            const I = float(0).toVar();
            If(u.splashOn.greaterThan(0.5), () => {
                const dep = splash.element(i).toVar() as any;
                If(dep.greaterThan(uint(0)), () => {
                    splash.element(i).assign(uint(0));
                    I.assign(float(dep).mul(1e-6 / (dx * dx)));
                });
            });
            const v: any = B.element(i);
            B.element(i).assign(lane1(v.x, v.y.sub(I.div(RHO))).mul(f(x).mul(f(z))));
        })().compute(NN);
        const unpack = Fn(() => {
            const [x, z] = cxz(instanceIndex);
            const px = uint(n).sub(x).mod(uint(n)), pz = uint(n).sub(z).mod(uint(n));
            const Z: any = (B.element(instanceIndex) as any).xy.mul(u.invNN), C: any = (B.element(pz.mul(n).add(px)) as any).xy.mul(u.invNN);
            S.element(instanceIndex).assign(vec4(Z.x.add(C.x).mul(0.5), Z.y.sub(C.y).mul(0.5), Z.y.add(C.y).mul(0.5), Z.x.sub(C.x).mul(-0.5)));
        })().compute(NN);

        // Output: ((1 − kx)·η̂, i·(kz + |k|)·η̂) → IFFT → texture (η, ∂η/∂x, ∂η/∂z, fold) + η buffer.
        const packOut = two ? Fn(() => {
            const { kx, kz, k } = modeOf(instanceIndex), st: any = S.element(instanceIndex);
            // Lane 2: i·(kz + |k|)·η̂ — ∂η/∂z in its real part, the fold measure IFFT(|k|η̂) in its imaginary part.
            const kzk = kz.add(k);
            const A = st.xy.mul(float(1).sub(kx)), Bz = vec2(st.y.mul(kzk).negate(), st.x.mul(kzk));
            B.element(instanceIndex).assign(vec4(A, Bz));
        })().compute(NN) : null;
        const writeOut = two ? Fn(() => {
            const [x, z] = cxz(instanceIndex), v: any = B.element(instanceIndex);
            textureStore(texture as any, uvec2(x, z), vec4(v.x, v.y, v.z, v.w));
            E.element(instanceIndex).assign(v.x);
        })().compute(NN) : null;
        // The strut band's output from the sponge's inverse transform (bandSchedule): B holds (η, φ) in space,
        // before the mask. η × this frame's mask; its slopes by 4th-order central differences (periodic) —
        // within 1 % of the spectral ones down to 16 cm, 85 % at the 8 cm ripples; fold 0 (unused).
        const outSpace = Fn(() => {
            const i = instanceIndex, [x, z] = cxz(i);
            const at = (ox: number, oz: number): any => {
                const xx = x.add(uint(n + ox)).mod(uint(n)), zz = z.add(uint(n + oz)).mod(uint(n));
                return (B.element(zz.mul(uint(n)).add(xx)) as any).x;
            };
            const d4 = (m2: any, m1: any, p1: any, p2: any) => m2.sub(p2).add(p1.sub(m1).mul(8)).mul(1 / (12 * dx));
            const m = maskAt(x, u.spongeBetaOut).mul(maskAt(z, u.spongeBetaOut));
            const eta = (B.element(i) as any).x.mul(m);
            const sx = d4(at(-2, 0), at(-1, 0), at(1, 0), at(2, 0)).mul(m), sz = d4(at(0, -2), at(0, -1), at(0, 1), at(0, 2)).mul(m);
            textureStore(texture as any, uvec2(x, z), vec4(eta, sx, sz, 0));
            E.element(i).assign(eta);
        })().compute(NN);

        // Pressure: the hull's ρ·g·max(0, sea − bottom) in space → forward FFT → hullSpec (1/N²).
        const pressureRaster = Fn(() => {
            const [x, z] = cxz(instanceIndex);
            const rel = vec2(float(x), float(z)).mul(dx);
            const m: any = u.toMap.mul(vec4(rel.x, 0, rel.y, 1));
            const g: any = u.hullGrid;                            // x0, z0, cell, 160
            const ci = floor(m.x.sub(g.x).div(g.z)), ck = floor(m.z.sub(g.y).div(g.z));
            const inside = ci.greaterThanEqual(0).and(ci.lessThan(g.w)).and(ck.greaterThanEqual(0)).and(ck.lessThan(g.w));
            const idx = uint(clamp(ck, 0, g.w.sub(1)).mul(g.w).add(clamp(ci, 0, g.w.sub(1))) as any);
            const bottom = (this.hullMap.element(idx) as any).x;
            const yb = (u.fromMap.mul(vec4(m.x, bottom, m.z, 1)) as any).y;
            // The sea (hundreds of components) is summed only under the hull.
            const hullP: any = float(0).toVar();
            If(inside.and(bottom.lessThan(1e5)), () => {
                const sea = (waveSurface(rel.add(u.origin)) as any).x;
                hullP.assign(max(float(0), sea.sub(yb)).mul(RHO * G));
            });
            B.element(instanceIndex).assign(lane1(hullP, 0));
        })().compute(NN);
        const pressureStore = Fn(() => {
            H.element(instanceIndex).assign((B.element(instanceIndex) as any).xy.mul(u.invNN));
        })().compute(NN);

        // Readback: η at up to 8 band-relative points (bilinear).
        const sample = Fn(() => {
            const j = int(instanceIndex);
            If(j.lessThan(u.nPts), () => {
                const c = (u.pts.element(j) as any).div(dx), c0: any = floor(c), t = c.sub(c0);
                const at = (ox: number, oz: number) => {
                    const ix = uint(clamp(c0.x.add(ox), 0, n - 1)), iz = uint(clamp(c0.y.add(oz), 0, n - 1));
                    return E.element(iz.mul(n).add(ix)) as any;
                };
                const v = at(0, 0).mul(float(1).sub(t.x)).add(at(1, 0).mul(t.x)).mul(float(1).sub(t.y))
                    .add(at(0, 1).mul(float(1).sub(t.x)).add(at(1, 1).mul(t.x)).mul(t.y));
                this.out.element(j).assign(v);
            });
        })().compute(8);

        const clear = Fn(() => { S.element(instanceIndex).assign(vec4(0)); })().compute(NN);
        return { advance, mask, unpack, packOut, writeOut, outSpace, pressureRaster, pressureStore, sample, clear };
    }

    /** One frame's kernels, its uniforms set (batched by step into a single compute call); `sponge`: the
     *  strut band's sponge decision (step's, by default). */
    frameKernels(f: BandFrame, sponge = this.sponge): any[] {
        this.lastFrame = f;
        const u = this.u, k = this.k;
        const finite = Number.isFinite(f.depth);
        u.depth.value = finite ? f.depth : 1e4;
        u.finiteDepth.value = finite ? 1 : 0;
        (u.el.array as Vector4[]).forEach((v, i) => v.fromArray(f.elements, 4 * i));
        u.nEl.value = f.count;
        u.hullOn.value = f.hull ? 1 : 0;
        u.splashOn.value = f.splash ? 1 : 0;
        const n = Math.min(Math.max(f.substeps, 1), MAX_SUBSTEPS);
        u.nSub.value = n;
        u.h.value = f.dt / n;
        u.dtFrame.value = f.dt;
        u.vel.value.set(f.velocity[0], f.velocity[1]);
        u.shift.value.set(f.shift[0], f.shift[1]);
        const beta = this.spec.split === 'strut' ? SPONGE_BETA_STRUT : SPONGE_BETA_BROAD;
        const exactPath = this.exact || this.spec.split === 'broad';
        const due = exactPath ? { due: true, substeps: n } : sponge;
        if (due.due) u.spongeBeta.value = spongeBetaPerFrame(beta, due.substeps);
        u.spongeBetaOut.value = spongeBetaPerFrame(beta, n);
        const list: any[] = [];
        if (f.hull) {
            this.hullMap.value.array.set(f.hull.data);
            this.hullMap.value.needsUpdate = true;
            u.toMap.value.copy(f.hull.toMap);
            u.fromMap.value.copy(f.hull.fromMap);
            u.hullGrid.value.set(f.hull.x0, f.hull.z0, f.hull.cell, 160);
            u.origin.value.set(f.hull.originX, f.hull.originZ);
        }
        for (const key of bandSchedule(exactPath ? 'broad' : 'strut', !!f.hull, due.due)) {
            if (key === 'fftInv') list.push(...this.fftInv);
            else if (key === 'fftFwd') list.push(...this.fftFwd);
            else list.push(k[key]);
        }
        return list;
    }

    /** One frame, batched into a single compute call (WebGPU orders the dispatches of a pass). */
    step(renderer: WebGPURenderer, f: BandFrame): void {
        this.sponge = this.spongeClock.tick(Math.min(Math.max(f.substeps, 1), MAX_SUBSTEPS));
        renderer.compute(this.frameKernels(f));
    }

    clear(renderer: WebGPURenderer): void {
        renderer.compute(this.k.clear);
    }

    /** η at band-relative points (≤ 8), resolved asynchronously (use it next frame). */
    async sample(renderer: WebGPURenderer, rel: Float32Array, count: number): Promise<Float32Array> {
        const u = this.u;
        u.nPts.value = Math.min(count, 8);
        (u.pts.array as Vector2[]).forEach((v, i) => v.set(rel[2 * i] ?? 0, rel[2 * i + 1] ?? 0));
        renderer.compute(this.k.sample);
        return new Float32Array(await renderer.getArrayBufferAsync(this.out.value));
    }

    dispose(): void {
        for (const node of [...Object.values(this.k).flat(), ...this.fftInv, ...this.fftFwd]) node?.dispose?.();
        for (const b of [this.state, this.hullSpec, this.fbuf, this.fscr, this.etaBuffer, this.splashBuffer, this.hullMap, this.out]) b?.value?.dispose?.();
        this.texture.dispose();
    }
}
