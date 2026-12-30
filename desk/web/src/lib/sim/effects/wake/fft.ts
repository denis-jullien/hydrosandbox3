// GPU FFTs (TSL), one interface (FftLike): centred spectrum, unnormalised both ways (the caller
// scales the forward result by 1/N²), two complex lanes per vec4 (η with its gradients in one pass) or one
// per vec2.
// FFT keeps a whole row in workgroup memory (one dispatch per direction); GlobalFFT (the fallback) is
// adapted from Poseidon (owenyuwono/poseidon, src/ocean/fft.js — MIT, © 2026 owenyuwono), itself a
// port of gasgiant/FFT-Ocean (MIT) FastFourierTransform.compute: a precomputed twiddle +
// butterfly-index table drives log2(N) horizontal then log2(N) vertical steps, ping-ponging between a
// field and a scratch buffer, with a (−1)^(x+y) permute for the centred spectrum. Changes: two complex
// lanes per vec4; the forward transform (twiddles not conjugated, the permute before); a global step
// parity (log2(N) may be odd: 512).
//
// MIT License — Copyright (c) 2026 owenyuwono. Permission is hereby granted, free of charge, to any
// person obtaining a copy of this software and associated documentation files (the "Software"), to
// deal in the Software without restriction, including without limitation the rights to use, copy,
// modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
// persons to whom the Software is furnished to do so, subject to the following conditions: The above
// copyright notice and this permission notice shall be included in all copies or substantial portions
// of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED.
//
// gasgiant/FFT-Ocean (https://github.com/gasgiant/FFT-Ocean) — MIT License,
// Copyright (c) 2020 Ivan Pensionerov: the same permission notice and warranty disclaimer apply.
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { WebGPURenderer } from 'three/webgpu';
import { Fn, attributeArray, cos, float, instanceIndex, sin, uint, vec2, vec4, workgroupArray, workgroupBarrier } from 'three/tsl';

const cmul = (a: any, b: any): any => vec2(a.x.mul(b.x).sub(a.y.mul(b.y)), a.x.mul(b.y).add(a.y.mul(b.x)));

function fillButterfly(array: Float32Array, N: number): void {
    const logN = Math.log2(N);
    for (let step = 0; step < logN; step++) {
        const b = N >> (step + 1);
        for (let j = 0; j < N / 2; j++) {
            const i = (2 * b * Math.floor(j / b) + (j % b)) % N;
            const X = Math.floor(j / b) * b;
            const re = Math.cos((2 * Math.PI * X) / N), im = -Math.sin((2 * Math.PI * X) / N);
            const put = (col: number, r: number, m: number) => {
                const o = (step * N + col) * 4;
                array[o] = r; array[o + 1] = m; array[o + 2] = i; array[o + 3] = i + b;
            };
            put(j, re, im);
            put(j + N / 2, -re, -im);
        }
    }
}

/** Complex lanes per element: 2 (vec4), or 1 (vec2, half the memory traffic) for a field that has one. */
export type Lanes = 1 | 2;
/** A storage buffer of n² elements of `lanes` lanes. */
export const laneField = (n: number, lanes: Lanes): any => (lanes === 1 ? attributeArray(n * n, 'vec2') : attributeArray(n * n, 'vec4'));
/** w · v in each lane of v. */
const lanesMul = (w: any, v: any, lanes: Lanes): any => (lanes === 1 ? cmul(w, v) : vec4(cmul(w, v.xy), cmul(w, v.zw)));

export interface FftLike {
    readonly N: number;
    readonly lanes: Lanes;
    /** Whether build() ping-pongs through `scratch` (GlobalFFT) or transforms in place (FFT). */
    readonly needsScratch: boolean;
    /** Kernels transforming `field` (`lanes` complex lanes per element) in place. */
    build(field: any, scratch: any, inverse: boolean): any[];
    /** Start-up check (both directions, all lanes) against analytic results. */
    selfTest(renderer: WebGPURenderer): Promise<boolean>;
}

/** Invocations per row: 256, or N/2 for short rows (each does ≥ 1 butterfly per stage). */
export const fftThreads = (N: number): number => Math.min(256, N / 2);

/** j with its low `bits` bits reversed. */
export function bitReverse(j: number, bits: number): number {
    let r = 0;
    for (let b = 0; b < bits; b++) r = (r << 1) | ((j >> b) & 1);
    return r;
}

/** CPU copy of FFT's two kernels (tests): the same load order, butterfly pairing, twiddles and
 *  centring signs, on N² × 4 values (two complex lanes, row-major), in place. */
export function fftMirror(data: Float64Array, N: number, inverse: boolean): void {
    const logN = Math.log2(N), T = fftThreads(N), P = N / T, sgn = inverse ? 1 : -1;
    const sh = new Float64Array(4 * N);
    for (const horizontal of [true, false]) {
        const signLoad = !inverse && horizontal, signStore = inverse && !horizontal;
        for (let line = 0; line < N; line++) {
            const addr = (j: number) => 4 * (horizontal ? line * N + j : j * N + line);
            const par = (j: number) => ((j + line) % 2 === 0 ? 1 : -1);
            for (let t = 0; t < T; t++) for (let r = 0; r < P; r++) {
                const j = t + r * T, s = signLoad ? par(j) : 1, d = 4 * bitReverse(j, logN), a = addr(j);
                for (let c = 0; c < 4; c++) sh[d + c] = data[a + c] * s;
            }
            for (let st = 0; st < logN; st++) {
                const half = 1 << st;
                for (let t = 0; t < T; t++) for (let r = 0; r < P / 2; r++) {
                    const b = t + r * T, pos = b % half;
                    const ia = 4 * (Math.floor(b / half) * 2 * half + pos), ib = ia + 4 * half;
                    const ang = (pos * sgn * Math.PI) / half, wr = Math.cos(ang), wi = Math.sin(ang);
                    for (let l = 0; l < 4; l += 2) {
                        const br = sh[ib + l], bi = sh[ib + l + 1], tr = wr * br - wi * bi, ti = wr * bi + wi * br;
                        const ar = sh[ia + l], ai = sh[ia + l + 1];
                        sh[ia + l] = ar + tr; sh[ia + l + 1] = ai + ti;
                        sh[ib + l] = ar - tr; sh[ib + l + 1] = ai - ti;
                    }
                }
            }
            for (let t = 0; t < T; t++) for (let r = 0; r < P; r++) {
                const j = t + r * T, s = signStore ? par(j) : 1, a = addr(j);
                for (let c = 0; c < 4; c++) data[a + c] = sh[4 * j + c] * s;
            }
        }
    }
}

/** The workgroup FFT: one workgroup per row (then per column) holds the whole line in workgroup
 *  memory — a bit-reversed load (the centring sign on a forward's first pass), log2(N) in-place
 *  radix-2 stages with a barrier between, a store (the centring sign on an inverse's last pass).
 *  Workgroup storage N · 16 B with two lanes: 16 KB at 1024, 32 KB at 2048 (requested, see webgpu.ts). */
export class FFT implements FftLike {
    readonly logN: number;
    readonly needsScratch = false;
    constructor(readonly N: number, readonly lanes: Lanes = 2) {
        if (!(N >= 4 && N <= 2048 && (N & (N - 1)) === 0)) throw new Error(`FFT: N = ${N} (a power of two, 4…2048)`);
        this.logN = Math.log2(N);
    }

    private pass(buf: any, horizontal: boolean, inverse: boolean): any {
        const N = this.N, logN = this.logN, T = fftThreads(N), P = N / T, sgn = inverse ? 1 : -1;
        const signLoad = !inverse && horizontal, signStore = inverse && !horizontal;
        const sh: any = this.lanes === 1 ? workgroupArray('vec2', N) : workgroupArray('vec4', N);
        return Fn(() => {
            const line = instanceIndex.div(uint(T)), t = instanceIndex.mod(uint(T));
            const addr = (j: any) => (horizontal ? line.mul(uint(N)).add(j) : j.mul(uint(N)).add(line));
            const parity = (j: any) => float(1).sub(float(j.add(line).mod(uint(2))).mul(2));   // (−1)^(x+y)
            const brev = (j: any) => {
                let r: any = uint(0);
                for (let b = 0; b < logN; b++) r = r.shiftLeft(uint(1)).bitOr(j.shiftRight(uint(b)).bitAnd(uint(1)));
                return r;
            };
            for (let r = 0; r < P; r++) {
                const j = t.add(uint(r * T));
                const v: any = buf.element(addr(j));
                sh.element(brev(j)).assign(signLoad ? v.mul(parity(j)) : v);
            }
            workgroupBarrier();
            for (let s = 0; s < logN; s++) {
                const half = 1 << s;
                for (let r = 0; r < P / 2; r++) {
                    const b = t.add(uint(r * T));                                   // butterfly 0 … N/2 − 1
                    const pos = b.mod(uint(half));
                    const ia = b.div(uint(half)).mul(uint(2 * half)).add(pos), ib = ia.add(uint(half));
                    const ang = float(pos).mul((sgn * Math.PI) / half);             // ±2π·pos / (2·half)
                    const w = vec2(cos(ang), sin(ang));
                    const A: any = sh.element(ia).toVar(), B: any = sh.element(ib).toVar();
                    const tb = lanesMul(w, B, this.lanes).toVar();
                    sh.element(ia).assign(A.add(tb));
                    sh.element(ib).assign(A.sub(tb));
                }
                workgroupBarrier();
            }
            for (let r = 0; r < P; r++) {
                const j = t.add(uint(r * T));
                const v: any = sh.element(j);
                buf.element(addr(j)).assign(signStore ? v.mul(parity(j)) : v);
            }
        })().compute(N * T, [T]);
    }

    build(field: any, _scratch: any, inverse: boolean): any[] {
        return [this.pass(field, true, inverse), this.pass(field, false, inverse)];
    }

    selfTest(renderer: WebGPURenderer): Promise<boolean> {
        return selfTestFft(this, renderer);
    }
}

/** The radix-2 FFT through global memory (the fallback). */
export class GlobalFFT implements FftLike {
    readonly logN: number;
    readonly needsScratch = true;
    readonly butterfly: any;
    constructor(readonly N: number, readonly lanes: Lanes = 2) {
        this.logN = Math.log2(N);
        this.butterfly = attributeArray(this.logN * N, 'vec4');
        fillButterfly(this.butterfly.value.array, N);
        this.butterfly.value.needsUpdate = true;
    }

    private step(src: any, dst: any, s: number, horizontal: boolean, inverse: boolean): any {
        const N = this.N, bf = this.butterfly;
        return Fn(() => {
            const id = instanceIndex, x = id.mod(uint(N)), y = id.div(uint(N));
            const data: any = bf.element(uint(s * N).add(horizontal ? x : y));
            const tw = inverse ? vec2(data.x, data.y.negate()) : vec2(data.x, data.y);
            const ia = horizontal ? y.mul(N).add(uint(data.z)) : uint(data.z).mul(N).add(x);
            const ib = horizontal ? y.mul(N).add(uint(data.w)) : uint(data.w).mul(N).add(x);
            const a: any = src.element(ia), b: any = src.element(ib);
            dst.element(id).assign(a.add(lanesMul(tw, b, this.lanes)));
        })().compute(N * N);
    }

    private permute(field: any): any {
        const N = this.N;
        return Fn(() => {
            const id = instanceIndex, x = id.mod(uint(N)), y = id.div(uint(N));
            const sign = float(1).sub(float(x.add(y).mod(uint(2))).mul(2));
            field.element(id).assign(field.element(id).mul(sign));
        })().compute(N * N);
    }

    /** Kernels transforming `field` in place, via `scratch`. */
    build(field: any, scratch: any, inverse: boolean): any[] {
        const out: any[] = [];
        if (!inverse) out.push(this.permute(field));
        let t = 0;
        for (const horizontal of [true, false]) {
            for (let s = 0; s < this.logN; s++, t++) {
                const even = t % 2 === 0;
                out.push(this.step(even ? field : scratch, even ? scratch : field, s, horizontal, inverse));
            }
        }
        if (inverse) out.push(this.permute(field));
        return out;
    }

    selfTest(renderer: WebGPURenderer): Promise<boolean> {
        return selfTestFft(this, renderer);
    }
}

/** Both directions, all lanes, against analytic results (the start-up check). Each dispatch in its
 *  own validation scope: a kernel the driver rejects fails the check (the caller falls back) instead of
 *  raising in the caller's scope — the constructor's, which dropped the whole layer. */
export async function selfTestFft(fft: FftLike, renderer: WebGPURenderer): Promise<boolean> {
    const N = fft.N, C = 2 * fft.lanes;
    const field: any = laneField(N, fft.lanes), scratch: any = fft.needsScratch ? laneField(N, fft.lanes) : null;
    const device = (renderer as any).backend?.device;
    const built: any[] = [];
    const release = () => { for (const k of built) k.dispose?.(); field.value.dispose?.(); scratch?.value.dispose?.(); };
    const run = async (fill: (a: Float32Array) => void, inverse: boolean): Promise<Float32Array | null> => {
        const a = field.value.array as Float32Array;
        a.fill(0);
        fill(a);
        field.value.needsUpdate = true;
        device?.pushErrorScope('validation');
        const kernels = fft.build(field, scratch, inverse);
        built.push(...kernels);
        renderer.compute(kernels);
        const rejected = device ? await device.popErrorScope() : null;
        if (rejected) { console.error(`[wake] FFT ${N} kernel rejected: ${rejected.message}`); return null; }
        return new Float32Array(await renderer.getArrayBufferAsync(field.value));
    };
    // Inverse: a centred impulse at (N/2 + 1, N/2) in lane 0 → e^{2πix/N}; lane 1 at DC → 1.
    const inv = await run((a) => { a[((N / 2) * N + N / 2 + 1) * C] = 1; if (C === 4) a[((N / 2) * N + N / 2) * C + 2] = 1; }, true);
    if (!inv) { release(); return false; }
    // Forward: cos(2πx/N) in lane 0 → N²/2 at the centred ±1 modes.
    const fwd = await run((a) => { for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) a[(y * N + x) * C] = Math.cos((2 * Math.PI * x) / N); }, false);
    if (!fwd) { release(); return false; }
    let err = 0;
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
        const o = (y * N + x) * C, ph = (2 * Math.PI * x) / N;
        err = Math.max(err, Math.abs(inv[o] - Math.cos(ph)), Math.abs(inv[o + 1] - Math.sin(ph)));
        if (C === 4) err = Math.max(err, Math.abs(inv[o + 2] - 1), Math.abs(inv[o + 3]));
    }
    const peak = fwd[((N / 2) * N + N / 2 + 1) * C] / (N * N);
    release();
    return err < 1e-3 && Math.abs(peak - 0.5) < 1e-3;
}
