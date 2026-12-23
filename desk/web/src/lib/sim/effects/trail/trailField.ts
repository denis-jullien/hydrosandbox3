// The wake trail & foam grid (GPU, TSL): world-fixed, toroidal (buffer cell b holds world cell w ≡ b mod N
// in the window), the window offset astern along the smoothed heading. One kernel per frame: cells that
// entered the window read 0; Poseidon's tent spread (maps.js) blended at each channel's physical
// diffusion, then decay (T 20 s, B 0.6 s, F two-stage 2 → 10 s, R 0.15 s); the surface-piercing parts'
// furrow (T) and bubble streak (B); the spray's landings (atomic deposits: B, R — no foam); breaking
// where the broad band folds (F); the hull's wash while it is wet (T, F); caps; the display texture
// (T, F, B, R).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector2, Vector3, Vector4, HalfFloatType, LinearFilter, RepeatWrapping } from 'three';
import { StorageTexture, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, Loop, clamp, exp, float, floor, instanceIndex, instancedArray, int, max, min, mix,
    select, smoothstep, textureStore, uint, uniform, uniformArray, uvec2, vec2, vec4,
} from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { detail, trail, wakeBands } from '$lib/sim/effects/waterHooks';
import { smoothForward } from '$lib/sim/effects/wake/band';
import { offsetF32 } from '$lib/sim/effects/wake/forcing';
import {
    BREAK_RATE, DEPOSIT_SCALE, D_B, D_F, D_T, FOAM_GAIN, FOLD_BREAK, F_MAX, LANDING_B_MAX, MAX_STRUT_STAMPS,
    TAU_B, TAU_FLOOR, TAU_R, TAU_T, WASH_RATE, blurWeight,
} from './params';
import { breaksFrom, packStruts, trailOrigin, washStrength, type StrutStamp, type TrailSpec } from './sources';

/** The wake bands the trail reads, in the order of its band uniforms, each with its split (which one
 *  breaks into foam is decided by the split, not by the index). */
const TRAIL_BANDS = [{ slot: wakeBands.broad, split: 'broad' }, { slot: wakeBands.strut, split: 'strut' }] as const;
import { makeDetailTexture } from './detailTexture';
import { plainU32View } from '$lib/sim/effects/storageViews';
import type { HullMapLike } from '$lib/sim/effects/wake/forcing';

export interface TrailFrame {
    dt: number; boat: Vector3; velocity: Vector3; struts: readonly StrutStamp[];
    hull: { map: HullMapLike; pose: Matrix4; wet: boolean } | null; speed: number;
}

let detailBaked = false;

export class TrailField {
    readonly n: number;
    readonly dx: number;
    readonly texture: StorageTexture;
    readonly depositBuffer: any;
    readonly rippleBuffer: any;
    private readonly a: any;
    private readonly b: any;
    private readonly hullMap: any;
    private readonly steps: [any, any];
    private flip = false;
    private origin: [number, number] | null = null;
    private forward: [number, number] = [0, 0];
    private readonly packed = new Float32Array(8 * MAX_STRUT_STAMPS);
    private readonly u = {
        origin: uniform(new Vector2()), prevOrigin: uniform(new Vector2()),
        wT: uniform(0), wF: uniform(0), wB: uniform(0),
        kT: uniform(1), kB: uniform(1), kR: uniform(1), dt: uniform(0),
        nStruts: uniform(0, 'int'),
        seg: uniformArray(Array.from({ length: MAX_STRUT_STAMPS }, () => new Vector4()), 'vec4'),
        prof: uniformArray(Array.from({ length: MAX_STRUT_STAMPS }, () => new Vector4()), 'vec4'),
        band: uniformArray([new Vector4(), new Vector4()], 'vec4'),     // per band: window origin − band origin (m) x, z, dx, n (0: off)
        washOn: uniform(0), wash: uniform(0),
        toMap: uniform(new Matrix4()), fromMap: uniform(new Matrix4()), hullGrid: uniform(new Vector4()),
        originWorld: uniform(new Vector2()),
    };

    constructor(readonly spec: TrailSpec) {
        this.n = spec.n;
        this.dx = spec.dx;
        const NN = this.n * this.n;
        this.a = instancedArray(NN, 'vec4');
        this.b = instancedArray(NN, 'vec4');
        this.depositBuffer = instancedArray(NN, 'uint').toAtomic();
        this.rippleBuffer = instancedArray(NN, 'uint').toAtomic();
        this.hullMap = instancedArray(160 * 160, 'vec2');
        this.texture = new StorageTexture(this.n, this.n);
        this.texture.type = HalfFloatType;
        this.texture.wrapS = this.texture.wrapT = RepeatWrapping;
        this.texture.minFilter = this.texture.magFilter = LinearFilter;
        this.texture.generateMipmaps = false;
        this.steps = [this.kernel(this.a, this.b), this.kernel(this.b, this.a)];
        trail.tex.value = this.texture;
        trail.dx.value = this.dx;
        trail.n.value = this.n;
        if (!detailBaked) {
            detailBaked = true;
            detail.value = makeDetailTexture(512);
        }
    }

    private kernel(src: any, dst: any): any {
        const N = this.n, dx = this.dx, u: any = this.u;
        const dep: any = plainU32View(this.depositBuffer), rip: any = plainU32View(this.rippleBuffer), hull: any = this.hullMap;
        const wrap = (i: any) => i.mod(N).add(N).mod(N);
        return Fn(() => {
            const i = instanceIndex;
            const bx = int(i.mod(N)), bz = int(i.div(N));
            const ox = int(u.origin.x), oz = int(u.origin.y);
            const wx = ox.add(wrap(bx.sub(ox))), wz = oz.add(wrap(bz.sub(oz)));
            const px = int(u.prevOrigin.x), pz = int(u.prevOrigin.y);
            const entered = (x: any, z: any): any => x.lessThan(px).or(x.greaterThanEqual(px.add(N))).or(z.lessThan(pz)).or(z.greaterThanEqual(pz.add(N)));
            const at = (ddx: number, ddz: number): any =>
                select(entered(wx.add(ddx), wz.add(ddz)), vec4(0), src.element(wrap(bz.add(ddz)).mul(N).add(wrap(bx.add(ddx)))));
            const c: any = at(0, 0);
            const tent: any = c.mul(0.25).add(at(1, 0).add(at(-1, 0)).add(at(0, 1)).add(at(0, -1)).mul(0.125))
                .add(at(1, 1).add(at(-1, 1)).add(at(1, -1)).add(at(-1, -1)).mul(0.0625));
            const T = mix(c.x, tent.x, u.wT).mul(u.kT).toVar();
            const F0 = mix(c.y, tent.y, u.wF);
            const tauF = float(2).add(float(8).mul(float(1).sub(smoothstep(0.1, 0.6, F0))));
            const F = F0.mul(exp(u.dt.negate().div(max(tauF, TAU_FLOOR)))).toVar();
            const B = mix(c.z, tent.z, u.wB).mul(u.kB).toVar();
            const R = c.w.mul(u.kR).toVar();
            // Window-relative position (m) of the cell centre: small numbers, exact.
            const p = vec2(float(wx.sub(ox)).add(0.5), float(wz.sub(oz)).add(0.5)).mul(dx);
            // The struts: the furrow (T) and the bubble line (B), Gaussian across the trailing-edge segment.
            Loop({ start: int(0), end: u.nStruts, condition: '<' }, ({ i: k }: any) => {
                const sg: any = u.seg.element(k), pr: any = u.prof.element(k);
                const a = sg.xy, ab = sg.zw.sub(sg.xy);
                const t = p.sub(a).dot(ab).div(max(ab.dot(ab), 1e-8)).clamp(0, 1);
                const d2 = p.sub(a.add(ab.mul(t))).dot(p.sub(a.add(ab.mul(t))));
                T.assign(max(T, exp(d2.negate().div(pr.x.mul(pr.x).mul(2))).mul(pr.y)));
                B.assign(max(B, exp(d2.negate().div(pr.z.mul(pr.z).mul(2))).mul(pr.w)));
            });
            // The spray's landings: bubbles only (u32 × 10⁶), consumed — spray leaves no lasting white.
            // Read and cleared through plain views (storageViews.ts): the spray's atomic adds ran in an
            // earlier dispatch; the cells holding none (most) are not written.
            const dLand = dep.element(i).toVar(), dRip = rip.element(i).toVar();
            If(dLand.greaterThan(uint(0)), () => { dep.element(i).assign(uint(0)); });
            If(dRip.greaterThan(uint(0)), () => { rip.element(i).assign(uint(0)); });
            const landed = float(dLand).mul(DEPOSIT_SCALE);
            B.assign(max(B, min(B.add(landed), LANDING_B_MAX)));   // landedBubbles
            R.addAssign(float(dRip).mul(DEPOSIT_SCALE));
            // Breaking: where the broad band folds (breaksFrom).
            const fold = float(0).toVar();
            TRAIL_BANDS.forEach(({ slot, split }, j) => {
                if (!breaksFrom(split)) return;
                const bd: any = u.band.element(j);
                const cells = p.add(bd.xy).div(bd.z);
                const inside = bd.w.greaterThan(0.5).and(cells.x.greaterThan(1)).and(cells.y.greaterThan(1))
                    .and(cells.x.lessThan(bd.w.sub(2))).and(cells.y.lessThan(bd.w.sub(2)));
                If(inside, () => {
                    fold.addAssign((slot.tex.sample(cells.add(0.5).div(slot.n)).level(float(0)) as any).w);
                });
            });
            F.addAssign(max(float(0), fold.sub(FOLD_BREAK)).mul(BREAK_RATE * FOAM_GAIN).mul(u.dt));
            // Hull wash while it is wet: cells whose posed hull bottom is below the sea.
            If(u.washOn.greaterThan(0.5), () => {
                const m: any = u.toMap.mul(vec4(p.x, 0, p.y, 1));
                const g: any = u.hullGrid;
                const ci = floor(m.x.sub(g.x).div(g.z)), ck = floor(m.z.sub(g.y).div(g.z));
                const insideH = ci.greaterThanEqual(0).and(ci.lessThan(g.w)).and(ck.greaterThanEqual(0)).and(ck.lessThan(g.w));
                const bottom = (hull.element(uint(clamp(ck, 0, g.w.sub(1)).mul(g.w).add(clamp(ci, 0, g.w.sub(1))) as any)) as any).x;
                const yb = (u.fromMap.mul(vec4(m.x, bottom, m.z, 1)) as any).y;
                // The sea (hundreds of components) is summed only under the hull.
                If(insideH.and(bottom.lessThan(1e5)), () => {
                    const sea = (waveSurface(p.add(u.originWorld)) as any).x;
                    If(yb.lessThan(sea), () => {
                        T.assign(max(T, u.wash));
                        F.addAssign(u.wash.mul(WASH_RATE * FOAM_GAIN).mul(u.dt));
                    });
                });
            });
            const out = vec4(min(T, 1) as any, min(F, F_MAX) as any, min(B, 1) as any, min(R, 1) as any);
            dst.element(i).assign(out);
            textureStore(this.texture as any, uvec2(bx as any, bz as any), out);
        })().compute(N * N);
    }

    step(renderer: WebGPURenderer, f: TrailFrame): void {
        const u: any = this.u, dx = this.dx, L = this.n * dx;
        this.forward = smoothForward(this.forward, f.velocity.x, f.velocity.z, f.dt);
        const origin = trailOrigin(f.boat.x, f.boat.z, this.forward[0], this.forward[1], this.spec);
        const prev = this.origin ?? [origin[0] + 2 * this.n, origin[1] + 2 * this.n];   // first frame: all entered
        u.prevOrigin.value.set(prev[0], prev[1]);
        u.origin.value.set(origin[0], origin[1]);
        this.origin = origin;
        const om: [number, number] = [origin[0] * dx, origin[1] * dx];             // f64 metres
        u.originWorld.value.set(om[0], om[1]);
        trail.center.value.set(om[0] + L / 2, om[1] + L / 2);
        trail.on.value = 1;
        u.dt.value = f.dt;
        u.wT.value = blurWeight(D_T, f.dt, dx); u.wF.value = blurWeight(D_F, f.dt, dx); u.wB.value = blurWeight(D_B, f.dt, dx);
        const k = (tau: number) => Math.exp(-f.dt / Math.max(tau, TAU_FLOOR));
        u.kT.value = k(TAU_T); u.kB.value = k(TAU_B); u.kR.value = k(TAU_R);
        u.nStruts.value = packStruts(f.struts, om, this.packed);
        (u.seg.array as Vector4[]).forEach((v, j) => v.set(this.packed[8 * j], this.packed[8 * j + 1], this.packed[8 * j + 2], this.packed[8 * j + 3]));
        (u.prof.array as Vector4[]).forEach((v, j) => v.set(this.packed[8 * j + 4], this.packed[8 * j + 5], this.packed[8 * j + 6], this.packed[8 * j + 7]));
        TRAIL_BANDS.forEach(({ slot }, j) => {
            const on = (slot.on.value as number) > 0.5;
            (u.band.array as Vector4[])[j].set(offsetF32(om[0], slot.originF64[0]), offsetF32(om[1], slot.originF64[1]), slot.dx.value as number, on ? (slot.n.value as number) : 0);
        });
        const wet = !!f.hull?.wet;
        u.washOn.value = wet ? 1 : 0;
        if (wet && f.hull) {
            this.hullMap.value.array.set(f.hull.map.data);
            this.hullMap.value.needsUpdate = true;
            u.wash.value = washStrength(f.speed);
            u.toMap.value.copy(f.hull.pose).invert().multiply(new Matrix4().makeTranslation(om[0], 0, om[1]));
            u.fromMap.value.makeTranslation(-om[0], 0, -om[1]).multiply(f.hull.pose);
            u.hullGrid.value.set(f.hull.map.x0, f.hull.map.z0, f.hull.map.cell, 160);
        }
        renderer.compute(this.steps[this.flip ? 1 : 0]);
        this.flip = !this.flip;
    }

    /** Start afresh (back from level 0): every cell re-enters next frame. */
    clear(): void {
        this.origin = null;
    }

    dispose(): void {
        if (trail.tex.value === this.texture) trail.on.value = 0;
        for (const s of this.steps) s.dispose?.();
        for (const b of [this.a, this.b, this.depositBuffer, this.rippleBuffer, this.hullMap]) b.value?.dispose?.();
        this.texture.dispose();
    }
}
