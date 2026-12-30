import { describe, expect, it } from 'vitest';
import { D0, FluidSim, anchorFor, checkDevice, edgeFromRow, emitterPlan, idle, poolScale, resumed, sheetLayers, sprayD, simDt, withValidation, wakeSlots } from './fluid';
import { Vector3 } from 'three';

describe('the spacing for a vessel (a full sheet fits in the pool)', () => {
    it('is 5 mm for the struts of the MiniPOC and of the SiFly, and 36 mm for those of the POC at medium quality', () => {
        expect(sprayD([0.085, 0.085, 0.093, 0.093], 16384)).toBe(D0);
        expect(sprayD([0.13], 16384)).toBe(D0);
        expect(sprayD([], 16384)).toBe(D0);
        expect(sprayD([0.898, 0.898, 0.695, 0.695], 16384)).toBeCloseTo(0.0361, 3);
        expect(sprayD([0.898, 0.898, 0.695, 0.695], 65536)).toBeCloseTo(0.0361 / 2, 3);
    });
    it('gives the plan its columns and rows', () => {
        const p = emitterPlan([{ band: 0.3, flowSpeed: 12.9 }], 1 / 60, 2, [0], 1, Infinity, 0.04);
        expect(Array.from(p.table.slice(1, 3))).toEqual([6, 3]);
    });
});

describe('fluid emitter plan (sheet area as a lattice)', () => {
    const a = 1.25 * D0;
    it('columns across the band × rows along the frame (exit speed 0.8·U) × layers, one inline sheet', () => {
        const p = emitterPlan([{ band: 0.05, flowSpeed: 6 }], 1 / 60, 2, [0]);
        const cols = Math.round(0.05 / a), rows = Math.floor((0.8 * 6) / 60 / a);
        expect(p.nEmit).toBe(cols * rows * 2);
        expect(Array.from(p.table.slice(0, 4))).toEqual([0, cols, rows, 2]);
        expect(p.emitters).toBe(1);
    });
    it('keeps the fractional rows for the next frame and skips empty emitters', () => {
        const carry = [0, 0];
        const p = emitterPlan([{ band: 0.05, flowSpeed: 6 }, { band: 0.05, flowSpeed: 0 }], 1 / 240, 1, carry);
        expect(p.carry[0]).toBeGreaterThan(0);
        expect(p.carry[0]).toBeLessThan(1);
        expect(p.emitters).toBeLessThanOrEqual(1);
        const q = emitterPlan([{ band: 0.05, flowSpeed: 6 }], 1 / 240, 1, p.carry);
        expect(q.nEmit + p.nEmit).toBeGreaterThan(0);
    });
    it('the rows of frames of any length are one lattice: the newest is the carried fraction of a row old', () => {
        const row = (1.25 * D0) / (0.8 * 6);                        // s between two rows
        let carry = [0], now = 0;
        const shed: number[] = [];
        for (const dt of [0.004, 0.0311, 0.0007, 1 / 60, 0.0004, 0.02]) {
            now += dt;
            const p = emitterPlan([{ band: 0.05, flowSpeed: 6 }], dt, 1, carry);
            carry = p.carry;
            for (let r = (p.nEmit && p.table[2]) - 1; r >= 0; r--) shed.push(now - ((r + carry[0]) / p.path[0]) * dt);
        }
        expect(shed.length).toBe(Math.floor(now / row));
        shed.forEach((t, k) => expect(t).toBeCloseTo((k + 1) * row, 9));
    });
    it('the table starts are cumulative', () => {
        const p = emitterPlan([{ band: 0.05, flowSpeed: 6 }, { band: 0.03, flowSpeed: 6 }], 1 / 60, 1, [0, 0]);
        expect(p.table[4]).toBe(p.table[1] * p.table[2] * p.table[3]);
        expect(p.nEmit).toBe(p.table[4] + p.table[5] * p.table[6] * p.table[7]);
    });
});

describe('fluid anchor', () => {
    it('snaps to whole 32 m cells, stays until the boat is 16 m away, then shifts', () => {
        const a = anchorFor(100.4, -50.2, null);
        expect(a.anchor).toEqual([96, -64]);
        expect(a.shift).toBeNull();
        expect(anchorFor(111, -50, a.anchor).shift).toBeNull();
        const b = anchorFor(113, -50, a.anchor);
        expect(b.anchor).toEqual([128, -64]);
        expect(b.shift).toEqual([32, 0, 0]);
    });
});

describe('sheet layers', () => {
    it('two thin layers at ×1 (a film for the anisotropic kernels), more with intensity ×, at most 6', () => {
        expect(sheetLayers(1)).toBe(2);
        expect(sheetLayers(4)).toBe(3);
        expect(sheetLayers(10)).toBe(4);
        expect(sheetLayers(50)).toBe(6);
    });
});

describe('review fixes (fluid)', () => {
    const inputs = [{ band: 0.05, flowSpeed: 6 }, { band: 0.05, flowSpeed: 6 }, { band: 0.05, flowSpeed: 6 }];
    it('scales every emitter together (the spray level, a filling pool) instead of starving the later ones', () => {
        const full = emitterPlan(inputs, 1 / 20, 2, [0, 0, 0]);
        const half = emitterPlan(inputs, 1 / 20, 2, [0, 0, 0], 0.5);
        expect(half.emitters).toBe(3);
        for (let e = 0; e < 3; e++) expect(half.table[e * 4 + 2]).toBeLessThanOrEqual(Math.ceil(full.table[e * 4 + 2] / 2));
        expect(half.nEmit).toBeLessThan(full.nEmit);
    });
    it('a per-frame cap thins all emitters proportionally (none dropped)', () => {
        const p = emitterPlan(inputs, 1 / 20, 2, [0, 0, 0], 1, 300);
        expect(p.nEmit).toBeLessThanOrEqual(300);
        expect(p.emitters).toBe(3);
    });
    it('the pool: full emission while under 70 % live, none at 95 %', () => {
        expect(poolScale(0, 1000)).toBe(1);
        expect(poolScale(700, 1000)).toBe(1);
        expect(poolScale(950, 1000)).toBe(0);
        expect(poolScale(825, 1000)).toBeCloseTo(0.5, 9);
    });
    it('the emitter plans with the step the solver takes (≤ 1/30 s): no denser rows on a hitch', () => {
        expect(simDt(1 / 60)).toBeCloseTo(1 / 60, 12);
        expect(simDt(0.05)).toBeCloseTo(1 / 30, 12);
    });
});

describe('device checks (review fix: failures reach the guard)', () => {
    const limits = { maxComputeInvocationsPerWorkgroup: 256, maxComputeWorkgroupSizeX: 256, maxStorageBuffersPerShaderStage: 10 };
    it('refuses a device that cannot run the kernels (compatibility mode, small limits)', () => {
        expect(() => checkDevice({ limits }, false)).not.toThrow();
        expect(() => checkDevice({ limits }, true)).toThrow(/compatibility/);
        expect(() => checkDevice({ limits: { ...limits, maxStorageBuffersPerShaderStage: 4 } }, false)).toThrow(/storage/);
        expect(() => checkDevice({ limits: { ...limits, maxStorageBuffersPerShaderStage: 8 } }, false)).toThrow(/storage/);   // the landing binds 9
        expect(() => checkDevice({ limits: { ...limits, maxStorageBuffersPerShaderStage: 9 } }, false)).toThrow(/storage/);   // the landing binds 10
        expect(() => checkDevice({ limits: { ...limits, maxComputeInvocationsPerWorkgroup: 128 } }, false)).toThrow(/workgroup/);
    });
    it('reports an asynchronous validation error from the build', async () => {
        let scope = 0;
        const errs: string[] = [];
        const device = {
            pushErrorScope: () => { scope++; },
            popErrorScope: async () => { scope--; return { message: 'bad shader' }; },
        };
        const built = withValidation(device, () => 42, (m) => errs.push(m));
        expect(built).toBe(42);
        await new Promise((r) => setTimeout(r, 0));
        expect(scope).toBe(0);
        expect(errs).toEqual(['bad shader']);
    });
});

describe('performance', () => {
    it('whole frames are skipped when nothing is alive, emitted or shifted', () => {
        expect(idle(0, 0, null)).toBe(true);
        expect(idle(0, 12, null)).toBe(false);
        expect(idle(5, 0, null)).toBe(false);
        expect(idle(0, 0, [32, 0, 0])).toBe(false);
    });
});

describe('small fixes', () => {
    it('the sheet is backed up to the trailing edge ballistically (gravity adds ½gA0² back)', () => {
        // A particle leaving the edge at pEdge, v (relative to the strut) — where is it at age A0?
        const A0 = 0.02, g = 9.81, pEdge = [1, 0.1, 2], vEdge = [-1, 2, 0.5], vStrut = [-6, 0, 0];
        const row = pEdge.map((p, k) => p + (vEdge[k] - vStrut[k]) * A0 - (k === 1 ? 0.5 * g * A0 * A0 : 0));
        const vRow = vEdge.map((v, k) => v - (k === 1 ? g * A0 : 0));
        const back = edgeFromRow(row, vRow, vStrut, A0, g);
        for (let k = 0; k < 3; k++) {
            expect(back.p[k]).toBeCloseTo(pEdge[k], 12);
            expect(back.v[k]).toBeCloseTo(vEdge[k], 12);
        }
    });
    it('spray coming back from 0 clears the pool (no frozen cloud resumes mid-air)', () => {
        expect(resumed(0, 0.5)).toBe(true);
        expect(resumed(0.5, 0.7)).toBe(false);
        expect(resumed(0.5, 0)).toBe(false);
    });
});

describe('wakeSlots', () => {
    it("packs each band's origin relative to the fluid anchor, n = 0 for a missing band", () => {
        const s = wakeSlots([{ ox: 100010, oz: 99990, dx: 1, n: 256 }], { x: 100000, z: 100000 });
        expect([...s]).toEqual([10, -10, 1, 256, 0, 0, 0, 0]);
    });
});

// The effects step by the sim time a frame advanced (poseTracker.frameSimDt): none while the sim is
// paused — a zero step would take every particle's velocity from Δx / dt (zeroed), dropping the
// spray where it hangs.
describe('a frame without sim time', () => {
    it('steps nothing: no device touched, no particle moved', () => {
        const sim = new FluidSim(64);
        const renderer = { get backend(): never { throw new Error('stepped'); } };
        expect(() => sim.step(renderer as never, new Vector3(), new Float32Array(0), [], [], 0, 2)).not.toThrow();
    });
});
