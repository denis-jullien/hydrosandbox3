import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import {
    EmissionHistory, FAN_LAUNCH, INLINE_LAUNCH, SPAWN_AGES, SPAWN_K, spawnGrid, bandHeight, feedHistories, launchVelocity,
    sheetPointAt, type SheetState,
} from './sheet';

const G = 9.81;
const state = (time: number, x = 0, patch: Partial<SheetState> = {}): SheetState => ({
    time, point: new Vector3(x, 0, 0), velocity: new Vector3(-6, 0, 0),
    chordDir: new Vector3(1, 0, 0), up: new Vector3(0, 1, 0), sideDir: new Vector3(0, 0, 1),
    flowSpeed: 6, chord: 0.09, thickness: 0.013, ...patch,
});

describe('EmissionHistory', () => {
    it('interpolates between frames, clamps to the newest briefly, null before the oldest, when stale or empty', () => {
        const h = new EmissionHistory();
        expect(h.sample(0)).toBeNull();
        h.push(state(1, 0));
        h.push(state(1.04, 10));
        expect(h.sample(1.02)!.point.x).toBeCloseTo(5, 9);
        expect(h.sample(1.07)!.point.x).toBe(10);
        expect(h.sample(1.2)).toBeNull();                   // the strut left the water: no new sheet
        expect(h.sample(0.5)).toBeNull();
    });
    it('keeps a bounded number of frames and forgets on clear', () => {
        const h = new EmissionHistory(4);
        for (let i = 0; i < 10; i++) h.push(state(i / 100, i));
        expect(h.sample(0.055)).toBeNull();               // older than the 4 kept
        expect(h.sample(0.075)!.point.x).toBeCloseTo(7.5, 9);
        h.clear();
        expect(h.sample(0.09)).toBeNull();
    });
});

describe('launchVelocity (the v2 fan profile)', () => {
    it('leaves at 0.8·U·(1 − 0.2k), 20° (bottom) → 45° (top) above the waterplane, relative to the strut', () => {
        const s = state(0);
        const top = launchVelocity(s, 1, 1, 1, new Vector3(), FAN_LAUNCH).sub(s.velocity);
        const bottom = launchVelocity(s, 0, 1, 1, new Vector3(), FAN_LAUNCH).sub(s.velocity);
        expect(top.length()).toBeCloseTo(0.8 * 6 * 0.8, 9);
        expect(top.y).toBeCloseTo(0.8 * 6 * 0.8 * Math.sin((45 * Math.PI) / 180), 9);
        expect(bottom.y / bottom.length()).toBeCloseTo(Math.sin((20 * Math.PI) / 180), 9);
        // apex of the top rim ≈ 0.37 m at 6 m/s (the 0.3–1 m curtain of a 3 m foiler)
        expect(top.y ** 2 / (2 * G)).toBeGreaterThan(0.3);
        expect(top.y ** 2 / (2 * G)).toBeLessThan(0.45);
    });
    it('splays the two sides symmetrically across the chord–up plane', () => {
        const s = state(0);
        const a = launchVelocity(s, 0.5, 1, 1, new Vector3(), FAN_LAUNCH).sub(s.velocity);
        const b = launchVelocity(s, 0.5, -1, 1, new Vector3(), FAN_LAUNCH).sub(s.velocity);
        expect(a.z).toBeCloseTo(-b.z, 9);
        expect(a.x).toBeCloseTo(b.x, 9);
        expect(a.z).toBeGreaterThan(0);
        // fanned aft: ≥ 25° of azimuth mid-band (the research note's ±30–60° droplet fan)
        expect(Math.atan2(a.z, a.x)).toBeGreaterThan((25 * Math.PI) / 180);
    });
    it('the intensity × raises the sheet (faster exit)', () => {
        const s = state(0);
        expect(launchVelocity(s, 1, 1, 16, new Vector3(), FAN_LAUNCH).sub(s.velocity).length())
            .toBeGreaterThan(launchVelocity(s, 1, 1, 1, new Vector3(), FAN_LAUNCH).sub(s.velocity).length());
    });
});

describe('bandHeight', () => {
    it('is ½ chord (≤ 0.3 m) above the Froude ramp, 0 at rest', () => {
        expect(bandHeight(state(0))).toBeCloseTo(0.045, 9);
        expect(bandHeight(state(0, 0, { flowSpeed: 0.3 }))).toBe(0);
        expect(bandHeight(state(0, 0, { chord: 2, flowSpeed: 20 }))).toBe(0.3);
    });
});

describe('review fixes', () => {
    it('forgets its history on re-entry after a gap (no rows interpolated across the dry spell)', () => {
        const h = new EmissionHistory();
        for (let i = 0; i <= 10; i++) h.push(state(i / 100, i));
        h.push(state(2, 100));                                   // back in the water 1.9 s later
        expect(h.sample(1)).toBeNull();
        expect(h.sample(2)!.point.x).toBe(100);
    });
    it('samples into a caller-owned state (allocation-free rebuild)', () => {
        const h = new EmissionHistory();
        h.push(state(1, 0));
        h.push(state(1.04, 10));
        const out = state(0);
        expect(h.sampleInto(1.02, out)).toBe(true);
        expect(out.point.x).toBeCloseTo(5, 9);
        expect(h.sampleInto(0.5, out)).toBe(false);
    });
    it('feeds one entry per emitter, keyed by id, whatever draws the sheets', () => {
        const hs: EmissionHistory[] = [];
        feedHistories([{ id: 3, point: new Vector3(1, 0, 0), pointVelocity: new Vector3(-6, 0, 0), chordDir: new Vector3(1, 0, 0),
            spanDir: new Vector3(0, -1, 0), sideDir: new Vector3(0, 0, 1), flowSpeed: 6, chord: 0.09, thickness: 0.013 }], hs, 5);
        const s = hs[3].sample(5)!;
        expect(s.point.x).toBe(1);
        expect(s.up.y).toBe(1);                                  // span pointed up
    });
});

describe('spawnGrid', () => {
    it('is empty without a history', () => {
        const out = new Float32Array(SPAWN_K * SPAWN_AGES.length * 6);
        expect(spawnGrid(new EmissionHistory(), 1, 1, 1, out, 0)).toBe(false);
    });
    it('holds the sheet points and velocities at its (k, age) nodes', () => {
        const h = new EmissionHistory();
        for (let i = 0; i <= 60; i++) h.push(state(i / 100, -0.06 * i));
        const n = SPAWN_K * SPAWN_AGES.length * 6;
        const out = new Float32Array(n + 12);
        expect(spawnGrid(h, 0.6, -1, 2, out, 12)).toBe(true);
        expect(SPAWN_AGES[0]).toBeCloseTo(0.02, 10);
        expect(SPAWN_AGES[SPAWN_AGES.length - 1]).toBeCloseTo(0.25, 10);
        const p = new Vector3(), v = new Vector3();
        for (let a = 0; a < SPAWN_AGES.length; a++) {
            for (let c = 0; c < SPAWN_K; c++) {
                sheetPointAt(h, 0.6, c / (SPAWN_K - 1), SPAWN_AGES[a], -1, 2, p, v);
                const i = 12 + (a * SPAWN_K + c) * 6;
                expect(out[i]).toBeCloseTo(p.x, 4);
                expect(out[i + 1]).toBeCloseTo(p.y, 4);
                expect(out[i + 2]).toBeCloseTo(p.z, 4);
                expect(out[i + 3]).toBeCloseTo(v.x, 4);
                expect(out[i + 4]).toBeCloseTo(v.y, 4);
                expect(out[i + 5]).toBeCloseTo(v.z, 4);
            }
        }
    });
    it('a young history repeats its oldest row for the older ages', () => {
        const h = new EmissionHistory();
        for (let i = 0; i <= 5; i++) h.push(state(i / 100, 0));
        const out = new Float32Array(SPAWN_K * SPAWN_AGES.length * 6);
        expect(spawnGrid(h, 0.05, 1, 1, out, 0)).toBe(true);
        const row = SPAWN_K * 6;
        for (let a = 1; a < SPAWN_AGES.length; a++) {
            for (let j = 0; j < row; j++) expect(out[a * row + j]).toBe(out[j]);   // only age 0.02 exists
        }
    });
});

describe('launch profiles', () => {
    it('the inline launch (rooster tail) leaves aft in the strut plane: no sideways splay, horizontal at the waterline → 28° at the top', () => {
        const s = state(0);
        const rel = (k: number, side: number) => launchVelocity(s, k, side, 1, new Vector3(), INLINE_LAUNCH).sub(s.velocity);
        for (const k of [0, 0.5, 1]) {
            expect(rel(k, 1).z).toBeCloseTo(0, 9);                         // sideDir = +z
            expect(rel(k, 1).distanceTo(rel(k, -1))).toBeCloseTo(0, 9);
        }
        const elev = (k: number) => (Math.atan2(rel(k, 1).y, rel(k, 1).x) * 180) / Math.PI;
        expect(elev(0)).toBeCloseTo(0, 6);                                 // the foot rides the water: no gap under the sheet
        expect(elev(1)).toBeCloseTo(28, 6);
    });
    it('the inline sheet is the default; the fan (v2) is a profile', () => {
        const s = state(0);
        const a = launchVelocity(s, 0.5, 1, 1, new Vector3()), b = launchVelocity(s, 0.5, 1, 1, new Vector3(), INLINE_LAUNCH);
        expect(a.distanceTo(b)).toBe(0);
        expect(launchVelocity(s, 0.5, 1, 1, new Vector3(), FAN_LAUNCH).sub(s.velocity).z).toBeGreaterThan(0.5);
    });
    it('the spawn grid takes the launch profile', () => {
        const h = new EmissionHistory();
        for (let i = 0; i <= 60; i++) h.push(state(i / 100));
        const n = SPAWN_K * SPAWN_AGES.length * 6;
        const a = new Float32Array(n), b = new Float32Array(n);
        spawnGrid(h, 0.6, 1, 1, a, 0, INLINE_LAUNCH);
        spawnGrid(h, 0.6, -1, 1, b, 0, INLINE_LAUNCH);
        for (let j = 0; j < n; j++) expect(a[j]).toBeCloseTo(b[j], 5);   // both sides one sheet
    });
});
