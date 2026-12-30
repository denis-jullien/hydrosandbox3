import { describe, expect, it, vi } from 'vitest';
import { Group, Matrix4, Vector3 } from 'three';
import { LOADS_TOPIC } from '$lib/vessel/viewLoads';
import { EPOCH_TOPIC, SpectralWake, shouldClear, wakeForSpray, wakeIdle, watchEpoch, type WakeInput } from './wake';
import { GpuBand } from './band';
import { FFT, GlobalFFT } from './fft';
import { get } from 'svelte/store';
import { activeStrut } from '$lib/sim/stores/wakeStatus';
import { deviceWorkgroupStorage } from '$lib/sim/webgpu';
import { BLANK_BAND, wakeBands } from '$lib/sim/effects/waterHooks';

const watched = vi.hoisted(() => [] as { match: (topic: string) => boolean; onMessage: (topic: string, m: unknown) => void }[]);
vi.mock('$lib/ros/topics', () => ({
    watchTopics: (match: (topic: string) => boolean, onMessage: (topic: string, m: unknown) => void) => {
        watched.push({ match, onMessage });
        return () => {};
    },
}));

describe('the epoch of the wake', () => {
    it('the wake reset reads the epoch of /fcs/plant/run (sent again at each reset: ruling R-T11c)', () => {
        expect(EPOCH_TOPIC).toBe('/fcs/plant/run');
        const epochs: number[] = [];
        watched.length = 0;
        watchEpoch((epoch) => epochs.push(epoch));
        const [w] = watched;
        expect(w.match('/fcs/plant/run')).toBe(true);
        expect(w.match('/fcs/plant/truth')).toBe(false);
        expect(w.match('/fcs/sample')).toBe(false);
        w.onMessage('/fcs/plant/run', { epoch: 3, dt_s: 0.005 });
        expect(epochs).toEqual([3]);
        // the watched epoch, against the last one, clears the field (a reset of the plant)
        expect(shouldClear(false, epochs[0], 2)).toBe(true);
        expect(shouldClear(false, epochs[0], 3)).toBe(false);
    });
});

describe('wakeForSpray (final review #1)', () => {
    it('the spray sees no wake while foam & wake is at 0: its landings would pile into a splash buffer no band drains', () => {
        const w = { ready: true };
        expect(wakeForSpray(0, w)).toBeNull();
        expect(wakeForSpray(1, { ready: false })).toBeNull();
        expect(wakeForSpray(1, null)).toBeNull();
        expect(wakeForSpray(0.5, w)).toBe(w);
    });
});

describe('wakeIdle (spec: idle skip once the field has decayed)', () => {
    it("skips only after 5 / γ0 = 250 s stopped below 0.2 m/s (a stopped boat's waves keep moving until then)", () => {
        expect(wakeIdle(0.1, 25)).toBe(false);
        expect(wakeIdle(0.1, 260)).toBe(true);
        expect(wakeIdle(3, 600)).toBe(false);
    });
});

describe('shouldClear (Review Focus 1)', () => {
    it('clears on a pose jump or a new simulator epoch, not otherwise', () => {
        expect(shouldClear(true, 1, 1)).toBe(true);
        expect(shouldClear(false, 2, 1)).toBe(true);
        expect(shouldClear(false, 1, 1)).toBe(false);
    });
});

describe('SpectralWake on a fake renderer (review fixes)', () => {
    const renderer: any = {
        compute: () => {},
        getArrayBufferAsync: async () => new Float32Array(8).fill(0.01).buffer,
        backend: { device: null },
    };
    const flush = () => new Promise((r) => setTimeout(r, 0));
    const input = (x: number, strutX: number): WakeInput => ({
        dt: 1 / 60, boat: new Vector3(x, 0, 0), velocity: new Vector3(8, 0, 0), angular: new Vector3(), vessel: new Group(),
        emitters: [{ id: 3, point: new Vector3(strutX, 0, 0), bottom: new Vector3(strutX, -0.8, 0), chordDir: new Vector3(1, 0, 0), chord: 0.1, thickness: 0.012, flowSpeed: 8 }],
        hull: null, seaHeight: () => 0, depth: Infinity, simT: 10, scene: null, densityKgm3: 1000, jumped: false, heightOn: true, splashOn: false,
    });
    const make = async () => {
        const w = new SpectralWake(renderer, 'low', () => {});
        await flush();                                   // the (fake) FFT self-test settles first
        w.ready = true;
        return w;
    };
    it("takes the hull's wetness from the frame (tested once a frame for the wake and the trail), not from the sea", async () => {
        const w = await make();
        let seaCalls = 0;
        const map = { nx: 8, nz: 8, x0: -1, z0: -1, cell: 0.25, data: new Float32Array(2 * 64).fill(-0.5) };
        w.step(renderer, { ...input(0, 0), hull: { map, pose: new Matrix4(), wet: false }, seaHeight: () => { seaCalls++; return 0; } });
        expect(seaCalls).toBe(0);
        w.dispose();
    });
    it('the strip forces of /fcs/view/loads force the bands; those of an epoch before a reset do not', async () => {
        const w = await make();
        const step = vi.spyOn(GpuBand.prototype, 'step');
        const vessel = new Group(), body = new Group();
        body.userData = { sceneFrame: 'body', sceneKind: 'body' };
        // body FSD → three.js world: forward → x, starboard → z, down → −y
        body.matrixWorld.makeBasis(new Vector3(1, 0, 0), new Vector3(0, 0, 1), new Vector3(0, -1, 0));
        vessel.add(body);
        const scene: any = {
            frames: [{ name: 'body', kind: 'body' }], meshes: [{ frame: 'body', strip: [0] }],
            lattice: { ring_corners: [0, 0, 0, 0, 0.2, 0, 0, 0.2, 0, 0, 0, 0], ring_strip: [0], strip_points: [0, 0, 0.5] },
        };
        const on = (topic: string) => watched.filter((e) => e.match(topic)).at(-1)!;
        const elements = () => {
            step.mockClear();
            w.step(renderer, { ...input(0, 0), vessel, emitters: [], scene });
            return (w as any).els.length;
        };
        on(EPOCH_TOPIC).onMessage(EPOCH_TOPIC, { epoch: 1 });
        expect(elements()).toBe(0);
        on(LOADS_TOPIC).onMessage(LOADS_TOPIC, { stamp: { sec: 10, nanosec: 0 }, epoch: 1, strip_force_n: new Float32Array([0, 0, -50]), hull_lift_n: new Float32Array(0) });
        expect(elements()).toBe(1);
        expect((w as any).els[0]).toMatchObject({ h: 0.5, s: 50, kind: 'P' });
        const wet = { stamp: { sec: 10, nanosec: 0 }, epoch: 1, strip_force_n: new Float32Array([0, 0, -50]), hull_lift_n: new Float32Array([300]), hull_point_m: new Float32Array([1, 0, 0]), hull_width_m: new Float32Array([1]) };
        on(LOADS_TOPIC).onMessage(LOADS_TOPIC, wet);
        expect(elements()).toBe(2);
        expect((w as any).els[1]).toMatchObject({ h: 0, sigma: 0.5, s: 300, kind: 'P' });
        on(LOADS_TOPIC).onMessage(LOADS_TOPIC, { ...wet, hull_lift_n: new Float32Array(0), hull_point_m: new Float32Array(0), hull_width_m: new Float32Array(0) });
        expect(elements()).toBe(1);
        on(EPOCH_TOPIC).onMessage(EPOCH_TOPIC, { epoch: 2 });
        expect(elements()).toBe(0);
        step.mockRestore();
        w.dispose();
    });
    it("the fine tile's offset comes from this frame's band origin (it lagged a frame: the V trailed the strut)", async () => {
        const w = await make();
        wakeBands.fineBox.value.set(100.08, -3.2, 10);
        w.step(renderer, input(100, 100));
        const [ox, oz] = wakeBands.broad.originF64;
        expect(wakeBands.broad.fine.value.x).toBeCloseTo(100.08 - ox, 4);
        expect(wakeBands.broad.fine.value.y).toBeCloseTo(-3.2 - oz, 4);
        w.dispose();
    });
    it("the struts' contact matches the read-back η by strut id (stale positions never matched at speed)", async () => {
        const w = await make();
        w.step(renderer, input(0, 0));                   // the readback is requested at x = 0
        await flush();
        w.step(renderer, input(1.5, 1.5));               // the strut moved on 1.5 m before the next contact
        expect(w.heightNear(1.5, 0)).toBeCloseTo(0.01, 6);
        w.dispose();
    });
    it("a readback aborted by the renderer's teardown (a hot reload's remount) is dropped quietly: no unhandled rejection, the next read still runs", async () => {
        const unhandled: unknown[] = [];
        const onUnhandled = (e: unknown) => unhandled.push(e);
        process.on('unhandledRejection', onUnhandled);
        const aborting: any = {
            ...renderer,
            getArrayBufferAsync: vi.fn()
                .mockRejectedValueOnce(new DOMException('Buffer was unmapped before mapping was resolved.', 'AbortError'))
                .mockResolvedValue(new Float32Array(8).fill(0.02).buffer),
        };
        const w = await make();
        w.step(aborting, input(0, 0));                   // the first read aborts
        await flush(); await flush();
        expect(unhandled).toEqual([]);
        for (let i = 0; i < 6; i++) w.step(aborting, input(0, 0));   // the next read, 6 frames on
        await flush();
        expect(w.heightNear(0, 0)).toBeCloseTo(0.02, 6);
        process.off('unhandledRejection', onUnhandled);
        w.dispose();
    });
    it('splash impulses only while the spray runs (splashOn → the strut band frame)', async () => {
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush();
        w.ready = true;
        const step = vi.spyOn(GpuBand.prototype, 'step');
        w.step(renderer, { ...input(0, 0), splashOn: false });
        expect(step.mock.calls.every(([, f]) => f.splash === false)).toBe(true);
        step.mockClear();
        w.step(renderer, { ...input(0, 0), splashOn: true });
        expect(step.mock.calls.map(([, f]) => f.splash)).toEqual([false, true]);   // broad, strut
        step.mockRestore();
        w.dispose();
    });
    it('High on a 16 KB device builds 1024² at 2 cm, never 2048² (Review Focus 3)', () => {
        deviceWorkgroupStorage.set(16384);
        const w = new SpectralWake(renderer, 'high', () => {});
        expect(w.bands.map((b) => [b.spec.n, b.spec.dx])).toEqual([[256, 1], [1024, 0.02]]);
        w.dispose();
    });
    it('the strut grid chosen in the Graphics panel (1024 on High) builds that band', () => {
        deviceWorkgroupStorage.set(32768);
        const w = new SpectralWake(renderer, 'high', () => {}, 1024);
        expect(w.bands.map((b) => [b.spec.n, b.spec.dx])).toEqual([[256, 1], [1024, 0.02]]);
        w.dispose();
        deviceWorkgroupStorage.set(16384);
    });
    it('a failed workgroup-FFT self-test rebuilds on GlobalFFT at the old sizes and stays on (Review Focus 2)', async () => {
        const bad = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(false);
        const good = vi.spyOn(GlobalFFT.prototype, 'selfTest').mockResolvedValue(true);
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush(); await flush();
        expect(w.bands.map((b) => [b.spec.n, b.spec.dx])).toEqual([[256, 1], [256, 0.06]]);
        expect(w.ready).toBe(true);
        expect(wakeBands.strut.tex.value).toBe(w.bands[1].texture);
        bad.mockRestore(); good.mockRestore(); err.mockRestore();
        w.dispose();
    });
    it('a self-test that rejects (a failed readback) also rebuilds on GlobalFFT (final review #1)', async () => {
        const bad = vi.spyOn(FFT.prototype, 'selfTest').mockRejectedValue(new Error('mapAsync failed'));
        const good = vi.spyOn(GlobalFFT.prototype, 'selfTest').mockResolvedValue(true);
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush(); await flush();
        expect(w.bands.map((b) => [b.spec.n, b.spec.dx])).toEqual([[256, 1], [256, 0.06]]);
        expect(w.ready).toBe(true);
        bad.mockRestore(); good.mockRestore(); err.mockRestore();
        w.dispose();
    });
    it('the fallback rejecting too leaves the wake off, logged, with no further rebuild', async () => {
        const bad = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(false);
        const worse = vi.spyOn(GlobalFFT.prototype, 'selfTest').mockRejectedValue(new Error('mapAsync failed'));
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush(); await flush(); await flush();
        expect(w.ready).toBe(false);
        expect(worse).toHaveBeenCalledTimes(2);      // one build: the broad band's two lanes, the strut band's one
        expect(err.mock.calls.some(([m]) => /stays off/.test(String(m)))).toBe(true);
        bad.mockRestore(); worse.mockRestore(); err.mockRestore();
        w.dispose();
    });
    it('publishes what the strut band runs: the built band once ready, the fallback, off, none after dispose (final review minor)', async () => {
        const ok = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(true);
        const w = new SpectralWake(renderer, 'medium', () => {});
        expect(get(activeStrut)).toBeNull();                                 // building
        await flush();
        expect(get(activeStrut)).toEqual({ n: 1024, dx: 0.02 });
        w.dispose();
        expect(get(activeStrut)).toBeNull();
        ok.mockRestore();
        const bad = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(false);
        const worse = vi.spyOn(GlobalFFT.prototype, 'selfTest').mockResolvedValue(false);
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        const v = new SpectralWake(renderer, 'medium', () => {});
        await flush(); await flush(); await flush();
        expect(get(activeStrut)).toBe('off');
        bad.mockRestore(); worse.mockRestore(); err.mockRestore();
        v.dispose();
    });
    it("publishes the band's smoothed heading for the fine tile (eased toward the velocity), none after dispose", async () => {
        const ok = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(true);
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush();
        for (let k = 0; k < 120; k++) w.step(renderer, { ...input(0, 0), velocity: new Vector3(0, 0, 8) });   // 2 s along +z
        const fwd = wakeBands.forwardF64!;
        expect(fwd[0]).toBeCloseTo(0, 6);
        expect(fwd[1]).toBeGreaterThan(0.5);                    // τ = 2 s: 1 − e⁻¹ ≈ 0.63 after 2 s
        expect(fwd[1]).toBeLessThan(0.7);
        w.dispose();
        expect(wakeBands.forwardF64).toBeNull();
        ok.mockRestore();
    });
    it("the forcing floor is the strut band's cell (2 cm on Medium): the 12 mm strut packs σ = 2 cm", async () => {
        const ok = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(true);
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush();
        w.step(renderer, input(0, 0));
        const strut: any = w.bands.find((b) => b.spec.split === 'strut');
        expect(strut.u.el.array[0].w).toBeCloseTo(0.02, 6);          // element 0's σ (x, z, h, σ)
        ok.mockRestore();
        w.dispose();
    });
    it("each band's own texture goes into its slot; dispose restores the blank (Review Focus 1)", async () => {
        const w = new SpectralWake(renderer, 'medium', () => {});
        const strut = w.bands.find((b) => b.spec.split === 'strut')!;
        expect(wakeBands.strut.tex.value).toBe(strut.texture);
        expect(wakeBands.strut.n.value).toBe(strut.spec.n);                  // set with the texture, before any step
        expect('size' in wakeBands.strut).toBe(false);                      // one uniform for the texels per side
        expect((strut.texture.image as { width: number }).width).toBe(strut.spec.n);
        w.dispose();
        expect(wakeBands.strut.tex.value).toBe(BLANK_BAND);
        expect(wakeBands.strut.n.value).toBe(4);                             // the blank's size
    });
    it('a move beyond the sponge ring (the level back from 0, far away) clears the band instead of wrapping the old field in', async () => {
        const w = await make();
        const clear = vi.spyOn(GpuBand.prototype, 'clear');
        w.step(renderer, input(0, 0));
        clear.mockClear();
        w.step(renderer, input(500, 500));
        expect(clear).toHaveBeenCalled();
        clear.mockRestore();
        w.dispose();
    });
});
