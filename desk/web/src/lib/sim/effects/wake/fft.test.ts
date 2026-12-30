import { describe, expect, it, vi } from 'vitest';
import { bitReverse, fftMirror, fftThreads, selfTestFft, type FftLike } from './fft';
import { fft2 } from './reference';

/** The FFT's contract with the reference: centred spectrum ((−1)^(x+y) before a forward, after an
 *  inverse), unnormalised both ways, two complex lanes per vec4. */
function oracle(data: Float64Array, N: number, inverse: boolean): Float64Array {
    const out = new Float64Array(data.length);
    for (let lane = 0; lane < 2; lane++) {
        const re = new Float64Array(N * N), im = new Float64Array(N * N);
        for (let i = 0; i < N * N; i++) { re[i] = data[4 * i + 2 * lane]; im[i] = data[4 * i + 2 * lane + 1]; }
        const sign = (i: number) => (((i % N) + Math.floor(i / N)) % 2 === 0 ? 1 : -1);
        if (!inverse) for (let i = 0; i < N * N; i++) { re[i] *= sign(i); im[i] *= sign(i); }
        fft2(re, im, N, N, inverse ? +1 : -1);
        if (inverse) for (let i = 0; i < N * N; i++) { re[i] *= sign(i); im[i] *= sign(i); }
        for (let i = 0; i < N * N; i++) { out[4 * i + 2 * lane] = re[i]; out[4 * i + 2 * lane + 1] = im[i]; }
    }
    return out;
}

describe('workgroup FFT (CPU mirror of the kernel)', () => {
    it('threads per row: N/2 below 512, then 256', () => {
        expect(fftThreads(8)).toBe(4);
        expect(fftThreads(512)).toBe(256);
        expect(fftThreads(2048)).toBe(256);
    });
    it('bit reversal over log2(N) bits', () => {
        expect(bitReverse(1, 3)).toBe(4);
        expect(bitReverse(6, 3)).toBe(3);
        expect(bitReverse(1, 11)).toBe(1024);
    });
    for (const N of [4, 8, 64, 256, 1024]) {
        it(`N = ${N}: forward and inverse match the reference (both lanes, centred, unnormalised)`, () => {
            let seed = N;
            const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5;
            for (const inverse of [false, true]) {
                const data = new Float64Array(N * N * 4).map(rnd), want = oracle(data, N, inverse);
                fftMirror(data, N, inverse);
                let err = 0, scale = 0;
                for (let i = 0; i < data.length; i++) { err = Math.max(err, Math.abs(data[i] - want[i])); scale = Math.max(scale, Math.abs(want[i])); }
                expect(err / scale).toBeLessThan(1e-12);
            }
        });
    }
    it('N = 2048 (the High strut band) forward', () => {
        const N = 2048, data = new Float64Array(N * N * 4);
        for (let i = 0; i < N * N; i++) { data[4 * i] = Math.cos(i * 0.37); data[4 * i + 3] = Math.sin(i * 0.11); }
        const want = oracle(data, N, false);
        fftMirror(data, N, false);
        let err = 0, scale = 0;
        for (let i = 0; i < data.length; i++) { err = Math.max(err, Math.abs(data[i] - want[i])); scale = Math.max(scale, Math.abs(want[i])); }
        expect(err / scale).toBeLessThan(1e-11);
    }, 120000);
});

// Final review #1: a kernel the driver rejects (a 32 KB var<workgroup> refused despite the granted
// limit, a WGSL quirk) must fail the self-test — so the wake rebuilds on GlobalFFT — instead of
// raising in the caller's error scope (the constructor's), which dropped the whole layer.
describe('selfTestFft (the start-up check)', () => {
    const N = 4;
    /** Readbacks that pass: the inverse's e^{2πix/N} in lane 0 and 1 in lane 1, the forward's N²/2 peak. */
    const answers = (C = 4) => {
        const inv = new Float32Array(N * N * C), fwd = new Float32Array(N * N * C);
        for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
            const o = (y * N + x) * C, ph = (2 * Math.PI * x) / N;
            inv[o] = Math.cos(ph); inv[o + 1] = Math.sin(ph);
            if (C === 4) inv[o + 2] = 1;
        }
        fwd[((N / 2) * N + N / 2 + 1) * C] = (N * N) / 2;
        return [inv.buffer, fwd.buffer];
    };
    const fft: FftLike = { N, lanes: 2, needsScratch: false, build: () => [] as never, selfTest: async () => true } as never;
    const fakeRenderer = (popped: unknown, log: string[], C = 4) => {
        const reads = answers(C);
        return {
            compute: () => { log.push('compute'); },
            getArrayBufferAsync: async () => reads.shift()!,
            backend: { device: {
                pushErrorScope: (f: string) => { log.push('push ' + f); },
                popErrorScope: async () => { log.push('pop'); return popped; },
            } },
        } as never;
    };
    it('a kernel rejected by validation fails it, inside its own error scope', async () => {
        const log: string[] = [];
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        expect(await selfTestFft(fft, fakeRenderer({ message: 'workgroup storage exceeds the limit' }, log))).toBe(false);
        expect(log.slice(0, 3)).toEqual(['push validation', 'compute', 'pop']);
        err.mockRestore();
    });
    it('checks a transform of one lane too', async () => {
        expect(await selfTestFft({ ...fft, lanes: 1 } as never, fakeRenderer(null, [], 2))).toBe(true);
    });
    it('disposes the kernels it built, on the passing and the rejected path (final review minor)', async () => {
        for (const popped of [null, { message: 'rejected' }]) {
            const built: { dispose: ReturnType<typeof vi.fn> }[] = [];
            const disposing: FftLike = { ...fft, build: () => { const k = { dispose: vi.fn() }; built.push(k); return [k] as never; } } as never;
            const err = vi.spyOn(console, 'error').mockImplementation(() => {});
            await selfTestFft(disposing, fakeRenderer(popped, []));
            err.mockRestore();
            expect(built.length).toBeGreaterThan(0);
            for (const k of built) expect(k.dispose).toHaveBeenCalledTimes(1);
        }
    });
    it('correct results with no validation error pass it (the scope leaves the normal path alone)', async () => {
        const log: string[] = [];
        expect(await selfTestFft(fft, fakeRenderer(null, log))).toBe(true);
        expect(log).toEqual(['push validation', 'compute', 'pop', 'push validation', 'compute', 'pop']);
    });
});
