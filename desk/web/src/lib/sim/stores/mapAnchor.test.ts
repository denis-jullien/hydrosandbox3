import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { Vector3 } from 'three';
import { worldDirToECEF, worldToECEF } from '$lib/sim/atmosphere/frame';
import {
    ANCHOR_LIMIT_M, anchorFrame, anchorStep, createAnchorController, isOnLand, isTooFar, landCheckDue, landStep, type AnchorTrack, type LandTrack, type XZ,
} from './mapAnchor';

describe('the map anchor', () => {
    const m = worldToECEF(46.45, 6.6, 372);
    it('the anchored frame maps the anchor onto the location; directions are unchanged', () => {
        const a = { x: -101734, z: 158729 };
        const f = anchorFrame(m, a);
        expect(new Vector3(a.x, 0, a.z).applyMatrix4(f).distanceTo(new Vector3().setFromMatrixPosition(m))).toBeLessThan(1e-3);
        const d = new Vector3(0.3, 0.8, -0.5).normalize();
        expect(worldDirToECEF(f, d.clone()).distanceTo(worldDirToECEF(m, d.clone()))).toBeLessThan(1e-12);
    });
    it('too far beyond 15 km from the anchor, not before', () => {
        expect(ANCHOR_LIMIT_M).toBe(15000);
        expect(isTooFar({ x: 100, z: 100 }, { x: 100 + 14999, z: 100 })).toBe(false);
        expect(isTooFar({ x: 100, z: 100 }, { x: 100 + 9000, z: 100 + 12001 })).toBe(true);
    });
    it('on land when the DEM is more than 2 m above the water level; an unknown ground or level is water', () => {
        expect(isOnLand(374.5, 372)).toBe(true);
        expect(isOnLand(373.9, 372)).toBe(false);
        expect(isOnLand(null, 372)).toBe(false);
        expect(isOnLand(900, null)).toBe(false);
    });
    it('the land check every 2 s or 50 m', () => {
        expect(landCheckDue(null, 0, { x: 0, z: 0 })).toBe(true);
        const last = { t: 10, x: 0, z: 0 };
        expect(landCheckDue(last, 11.9, { x: 30, z: 0 })).toBe(false);
        expect(landCheckDue(last, 12, { x: 0, z: 0 })).toBe(true);
        expect(landCheckDue(last, 10.5, { x: 30, z: 40 })).toBe(true);
    });
    it('each frame: silent anchoring at the first pose (even 188 km out) and on a simulator restart, a jump when too far, nothing without a pose', () => {
        const track: AnchorTrack = { anchored: false, prev: null };
        expect(anchorStep(track, { x: 0, z: 0 }, null)).toBeNull();                      // no pose yet
        expect(track.anchored).toBe(false);
        expect(anchorStep(track, { x: 0, z: 0 }, { x: -101734, z: 158729 })).toBe('anchor');
        const a = { x: -101734, z: 158729 };
        expect(anchorStep(track, a, { x: a.x + 6, z: a.z })).toBeNull();
        expect(anchorStep(track, a, { x: a.x + 15001, z: a.z })).toBe('anchor');         // a 15 km step: a restart
        expect(anchorStep(track, a, { x: a.x + 15002, z: a.z })).toBe('far');
        track.anchored = false;                                                            // a location change
        expect(anchorStep(track, a, { x: a.x + 15003, z: a.z })).toBe('anchor');
    });
    // Final review #1: a location that is itself land (a shore, a narrow harbour, inland) put the boat
    // back on land at each jump — WASTED every ≈ 5 s, forever.
    it('a land reading jumps only after a water reading since the last anchoring (a location on land never loops)', () => {
        const land: LandTrack = { seenWater: false };
        expect(landStep(land, true)).toBe(false);          // anchored on land: stays, no loop
        expect(landStep(land, true)).toBe(false);
        expect(landStep(land, false)).toBe(false);         // water …
        expect(land.seenWater).toBe(true);
        expect(landStep(land, true)).toBe(true);           // … then land: a real grounding, jump
    });
    // Final review #2: takram is loaded only through the runtime's dynamic import (a broken takram
    // build only stops the 3D viewer); this module is statically imported by the viewer.
    it('imports nothing from takram (the geodetic conversion comes through the runtime)', () => {
        expect(readFileSync(new URL('./mapAnchor.ts', import.meta.url), 'utf8')).not.toMatch(/@takram/);
    });
});

// Final review minor #8: the per-frame scheduling (anchoring, the far jump, the land checks and their
// results) as a controller over injected stores, so it is testable.
describe('the anchor controller', () => {
    const rig = (opts: { terrain?: boolean; level?: number | null } = {}) => {
        let boat: XZ | null = { x: 0, z: 0 };
        let anchor: XZ = { x: 0, z: 0 };
        const reads: Array<(g: number | null) => void> = [];
        const deps = {
            boat: () => boat,
            anchor: () => anchor,
            setAnchor: vi.fn((p: XZ) => { anchor = p; }),
            wasted: vi.fn((jump: () => void) => { jump(); return true; }),
            groundAt: vi.fn(() => new Promise<number | null>((r) => reads.push(r))),
            level: () => (opts.level === undefined ? 372 : opts.level),
            terrainOn: () => opts.terrain ?? true,
        };
        const c = createAnchorController(deps);
        return { c, deps, reads, move: (p: XZ | null) => { boat = p; }, anchor: () => anchor };
    };
    const settle = () => new Promise((r) => setTimeout(r, 0));

    it('anchors silently at the first pose; nothing without one', () => {
        const r = rig();
        r.move(null);
        r.c.tick(0.016);
        expect(r.deps.setAnchor).not.toHaveBeenCalled();
        r.move({ x: -101734, z: 158729 });
        r.c.tick(0.016);
        expect(r.deps.setAnchor).toHaveBeenCalledWith({ x: -101734, z: 158729 });
        expect(r.deps.wasted).not.toHaveBeenCalled();
    });
    it('too far: WASTED, whose jump re-anchors at the boat', () => {
        const r = rig({ terrain: false });
        r.c.tick(0.016);
        r.move({ x: 15001, z: 0 });
        r.c.tick(0.016);                                   // a 15 km step in one frame: a restart
        r.move({ x: 15002, z: 0 });
        r.c.tick(0.016);
        expect(r.deps.wasted).not.toHaveBeenCalled();      // the restart re-anchored at 15001
        for (let x = 15002; x <= 31000; x += 900) { r.move({ x, z: 0 }); r.c.tick(0.016); }   // 900 m steps: sailing
        expect(r.deps.wasted).toHaveBeenCalledTimes(1);
        expect(r.anchor().x).toBeGreaterThan(30000);
    });
    it('reads the ground every 2 s or 50 m, one read at a time, only with the terrain and its level', async () => {
        const off = rig({ terrain: false });
        off.c.tick(0.016); off.c.tick(0.016);
        expect(off.deps.groundAt).not.toHaveBeenCalled();
        const noLevel = rig({ level: null });
        noLevel.c.tick(0.016); noLevel.c.tick(0.016);
        expect(noLevel.deps.groundAt).not.toHaveBeenCalled();
        const r = rig();
        r.c.tick(0.016);                                   // anchors
        r.c.tick(0.016);                                   // first read
        r.c.tick(0.5);                                     // still in flight: no second read
        expect(r.deps.groundAt).toHaveBeenCalledTimes(1);
        r.reads[0](372); await settle();
        r.c.tick(1);                                       // 1.5 s, 0 m since the read started: not due
        expect(r.deps.groundAt).toHaveBeenCalledTimes(1);
        r.c.tick(1.1);
        expect(r.deps.groundAt).toHaveBeenCalledTimes(2);
    });
    it('land jumps only after water since the anchoring; a location on land never loops; a failed read clears', async () => {
        const r = rig();
        r.c.tick(0.016); r.c.tick(0.016);
        r.reads[0](400); await settle();                   // land straight after anchoring: stays
        expect(r.deps.wasted).not.toHaveBeenCalled();
        r.c.tick(2.1); r.reads[1](372); await settle();    // water
        r.c.tick(2.1); r.reads[2](400); await settle();    // land after water: a grounding
        expect(r.deps.wasted).toHaveBeenCalledTimes(1);
        const f = rig();
        f.deps.groundAt.mockImplementationOnce(() => Promise.reject(new Error('offline')));
        f.c.tick(0.016); f.c.tick(0.016); await settle();
        f.c.tick(2.1);
        expect(f.deps.groundAt).toHaveBeenCalledTimes(2);  // not stuck "in flight"
    });
    it('a read that finishes after a re-anchoring is dropped (it was taken elsewhere)', async () => {
        const r = rig();
        r.c.tick(0.016); r.c.tick(0.016);
        r.reads[0](372); await settle();                   // water: seenWater
        r.c.tick(2.1);                                     // a read starts …
        r.c.relocate(); r.c.tick(0.016);                   // … the location changes: re-anchored
        r.reads[1](400); await settle();                   // the old read says land
        expect(r.deps.wasted).not.toHaveBeenCalled();
    });
});

