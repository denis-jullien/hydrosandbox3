// The map anchor (spec 2026-09-28-map-anchor-design.md): the world point the location maps onto. Set
// silently to the boat at the Atmosphere sky's first pose, on a location change and on a simulator
// restart (a pose jump); moved to the boat by a jump — behind the WASTED screen — when it sails too far
// or onto land. Session only; the simulator is never told.
// No takram import: the viewer imports this module statically, and takram only loads through the
// runtime's dynamic import (a broken build only stops the 3D viewer); the geodetic conversion is the
// runtime's worldToGeodetic.
import { writable } from 'svelte/store';
import { Matrix4 } from 'three';

export const ANCHOR_LIMIT_M = 15000;   // the flat water floods ≈ 18 m of distant shore there (ρ² / 2R)
export const LAND_MARGIN_M = 2;
export const LAND_CHECK_S = 2;
export const LAND_CHECK_M = 50;
/** A pose step longer than this in one frame is a simulator restart, not sailing. */
export const TELEPORT_M = 1000;

export interface XZ { x: number; z: number }

export const mapAnchor = writable<XZ>({ x: 0, z: 0 });

/** worldToECEF with the anchor at the location: m × translate(−x, 0, −z) (directions unchanged). */
export function anchorFrame(m: Matrix4, a: XZ): Matrix4 {
    return m.clone().multiply(new Matrix4().makeTranslation(-a.x, 0, -a.z));
}

const dist = (a: XZ, b: XZ): number => Math.hypot(b.x - a.x, b.z - a.z);

export const isTooFar = (anchor: XZ, boat: XZ, limit = ANCHOR_LIMIT_M): boolean => dist(anchor, boat) > limit;

/** The DEM under the boat more than LAND_MARGIN_M above the location's water level; unknown is water. */
export const isOnLand = (groundM: number | null, levelM: number | null): boolean =>
    groundM !== null && levelM !== null && groundM > levelM + LAND_MARGIN_M;

export const landCheckDue = (last: ({ t: number } & XZ) | null, t: number, boat: XZ): boolean =>
    !last || t - last.t >= LAND_CHECK_S || dist(last, boat) >= LAND_CHECK_M;

export interface LandTrack { seenWater: boolean }

/** A land reading jumps only after a water reading since the last anchoring (reset seenWater there):
 *  a location that is itself land — a shore, a narrow harbour, inland — never loops, and a stale reading
 *  (the previous location's level, a check started before a jump) cannot jump. */
export function landStep(track: LandTrack, onLand: boolean): boolean {
    if (!onLand) {
        track.seenWater = true;
        return false;
    }
    return track.seenWater;
}

export interface AnchorTrack { anchored: boolean; prev: XZ | null }

/** The per-frame decision: 'anchor' (silently, to the boat: the first pose, or a pose jump — a
 *  simulator restart), 'far' (a jump), or null. Updates track. */
export function anchorStep(track: AnchorTrack, anchor: XZ, boat: XZ | null, limit = ANCHOR_LIMIT_M): 'anchor' | 'far' | null {
    if (!boat) return null;
    const restart = track.prev !== null && dist(track.prev, boat) > TELEPORT_M;
    track.prev = { x: boat.x, z: boat.z };
    if (!track.anchored || restart) {
        track.anchored = true;
        return 'anchor';
    }
    return isTooFar(anchor, boat, limit) ? 'far' : null;
}

/** What the controller reads and drives (the stores, the WASTED sequence, the DEM read). */
export interface AnchorDeps {
    boat(): XZ | null;
    anchor(): XZ;
    setAnchor(p: XZ): void;
    /** Shows the WASTED sequence and calls jump at full grey (ignored while one shows). */
    wasted(jump: () => void): boolean;
    /** The DEM height under a world point, null when unreadable. */
    groundAt(p: XZ): Promise<number | null>;
    /** The location's water level (null without terrain). */
    level(): number | null;
    terrainOn(): boolean;
    limit?: number;
}

/** The map anchor's per-frame logic: silent anchoring (first pose, relocate(), a simulator restart),
 *  the far jump, and the land checks — one DEM read at a time, every 2 s or 50 m, with the terrain
 *  and its level; a read finishing after a re-anchoring is dropped (it was taken elsewhere). */
export function createAnchorController(d: AnchorDeps): { tick(dt: number): void; relocate(): void } {
    const track: AnchorTrack = { anchored: false, prev: null };
    const land: LandTrack = { seenWater: false };
    let lastCheck: ({ t: number } & XZ) | null = null;
    let checking = false;
    let clock = 0;
    let generation = 0;
    const anchorAt = (p: XZ) => {
        d.setAnchor({ x: p.x, z: p.z });
        lastCheck = null;
        land.seenWater = false;
        generation++;
    };
    const jump = () => {
        const p = d.boat();
        if (p) anchorAt(p);
    };
    return {
        relocate() {
            track.anchored = false;
        },
        tick(dt) {
            clock += dt;
            const p = d.boat();
            const step = anchorStep(track, d.anchor(), p, d.limit ?? ANCHOR_LIMIT_M);
            if (!p) return;
            if (step === 'anchor') return anchorAt(p);
            if (step === 'far') return void d.wasted(jump);
            if (checking || !d.terrainOn() || d.level() === null || !landCheckDue(lastCheck, clock, p)) return;
            lastCheck = { t: clock, x: p.x, z: p.z };
            checking = true;
            const at = generation;
            d.groundAt(p).then(
                (ground) => {
                    checking = false;
                    if (at === generation && landStep(land, isOnLand(ground, d.level()))) d.wasted(jump);
                },
                () => {
                    checking = false;
                },
            );
        },
    };
}

