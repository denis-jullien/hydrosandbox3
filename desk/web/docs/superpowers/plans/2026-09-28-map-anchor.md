# The Map Anchor and the WASTED Jump Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the boat always sails on the chosen location's water: the viewer re-anchors the map when the boat is too far or on land, behind a GTA V style "wasted" screen; the simulator is never told.

**Architecture:** a session-only anchor (the world point the location maps onto) offsets the one `frame` everything geographic derives from (`AtmosphereSky.svelte`). A renderless `MapAnchor.svelte` inside the Atmosphere sky decides each frame (pure `anchorStep`: anchor silently at the first pose / a simulator restart, jump when too far) and every 2 s / 50 m reads the DEM under the boat (`heightAt.ts`, the terrain's Terrarium tiles) against the terrain's published water level. A jump runs the `wasted.ts` sequence; `WastedOverlay.svelte` draws it (CSS) and the anchor moves at full grey.

**Tech Stack:** Svelte 5 (runes), Threlte (`useTask`), three.js r186, `@takram/three-geospatial` (Geodetic), vitest.

**Spec:** `docs/superpowers/specs/2026-09-28-map-anchor-design.md`

## Global Constraints

- The viewer only: nothing is sent to the simulator (no topic, service or parameter).
- The anchor is session-only (a module store, never persisted).
- The Atmosphere sky only (`MapAnchor` mounts inside `AtmosphereSky.svelte`).
- `ANCHOR_LIMIT_M` = 15 km; `LAND_MARGIN_M` = 2 m; the land check every 2 s or 50 m travelled.
- `WASTED_FADE_IN` = 0.8 s, `WASTED_HOLD` = 1.5 s, `WASTED_FADE_OUT` = 0.8 s; the jump once, at full grey; a jump requested while showing is ignored.
- No external font (a heavy serif stack).
- A failed DEM read counts as water (no jump).
- Branch `beauty`; commits end with the session trailer (`Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`); stage only the files the task names (the working tree holds unrelated uncommitted cloud files and `.gitignore` / `.mcp.json`, never staged).
- Run the Svelte autofixer on every Svelte file written.

## Review Focus

- The page loads with the simulator's boat already far from its origin (today 188 km): anchored silently at the first pose, no jump, no overlay — Task 1's `anchorStep` test.
- No pose yet (no simulator connection): nothing happens, no error — Task 1's `anchorStep` test.
- The DEM tile cannot be read (offline, 404): counted as water, no jump — Task 2's `sampleHeightAt` test and Task 1's `isOnLand` test.
- Jump requests while the overlay shows (the boat stays too far until the jump; a land result arriving): ignored, the jump fires once — Task 3's controller test.
- The Atmosphere sky unmounts mid-sequence (a sky switch): the pending jump is cancelled — Task 3's `cancelWasted` test.

---

### Task 1: The anchor store and its rules

**Files:**
- Create: `src/lib/sim/stores/mapAnchor.ts`
- Test: `src/lib/sim/stores/mapAnchor.test.ts`

**Interfaces:**
- Consumes: `worldToECEF(latDeg, lonDeg, altM): Matrix4`, `worldDirToECEF(m, dir, out?)` from `$lib/sim/atmosphere/frame` (tests only).
- Produces: `ANCHOR_LIMIT_M`, `LAND_MARGIN_M`, `LAND_CHECK_S`, `LAND_CHECK_M`, `TELEPORT_M`; `interface XZ { x: number; z: number }`; `mapAnchor: Writable<XZ>`; `anchorFrame(m: Matrix4, a: XZ): Matrix4`; `worldToGeodetic(frame: Matrix4, p: XZ): { latDeg: number; lonDeg: number }`; `isTooFar(anchor: XZ, boat: XZ, limit?): boolean`; `isOnLand(groundM: number | null, levelM: number | null): boolean`; `landCheckDue(last: ({ t: number } & XZ) | null, t: number, boat: XZ): boolean`; `interface AnchorTrack { anchored: boolean; prev: XZ | null }`; `anchorStep(track: AnchorTrack, anchor: XZ, boat: XZ | null, limit?): 'anchor' | 'far' | null`.

- [ ] **Step 1: Write the failing test** — `src/lib/sim/stores/mapAnchor.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { worldDirToECEF, worldToECEF } from '$lib/sim/atmosphere/frame';
import {
    ANCHOR_LIMIT_M, anchorFrame, anchorStep, isOnLand, isTooFar, landCheckDue, worldToGeodetic, type AnchorTrack,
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
    it("a world point's geodetic position through the frame: the anchor is the location, x east, −z north", () => {
        const a = { x: 5000, z: -2000 };
        const f = anchorFrame(m, a);
        const g = worldToGeodetic(f, a);
        expect(g.latDeg).toBeCloseTo(46.45, 6);
        expect(g.lonDeg).toBeCloseTo(6.6, 6);
        const e = worldToGeodetic(f, { x: a.x + 1000, z: a.z });
        expect((e.lonDeg - 6.6) * 111320 * Math.cos((46.45 * Math.PI) / 180)).toBeCloseTo(1000, -1);
        expect(worldToGeodetic(f, { x: a.x, z: a.z - 1000 }).latDeg).toBeGreaterThan(46.45);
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
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npx vitest run src/lib/sim/stores/mapAnchor.test.ts`
Expected: FAIL — `Failed to resolve import "./mapAnchor"`.

- [ ] **Step 3: Implement** — `src/lib/sim/stores/mapAnchor.ts`:

```ts
// The map anchor (spec 2026-09-28-map-anchor-design.md): the world point the location maps onto. Set
// silently to the boat at the Atmosphere sky's first pose, on a location change and on a simulator
// restart (a pose jump); moved to the boat by a jump — behind the WASTED screen — when it sails too far
// or onto land. Session only; the simulator is never told.
import { writable } from 'svelte/store';
import { Matrix4, Vector3 } from 'three';
import { Geodetic } from '@takram/three-geospatial';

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

const scratch = new Vector3();
const geodetic = new Geodetic();
/** The geodetic position (degrees) of a point on the water plane, through an anchored frame. */
export function worldToGeodetic(frame: Matrix4, p: XZ): { latDeg: number; lonDeg: number } {
    geodetic.setFromECEF(scratch.set(p.x, 0, p.z).applyMatrix4(frame));
    return { latDeg: (geodetic.latitude * 180) / Math.PI, lonDeg: (geodetic.longitude * 180) / Math.PI };
}

const dist = (a: XZ, b: XZ): number => Math.hypot(b.x - a.x, b.z - a.z);

export const isTooFar = (anchor: XZ, boat: XZ, limit = ANCHOR_LIMIT_M): boolean => dist(anchor, boat) > limit;

/** The DEM under the boat more than LAND_MARGIN_M above the location's water level; unknown is water. */
export const isOnLand = (groundM: number | null, levelM: number | null): boolean =>
    groundM !== null && levelM !== null && groundM > levelM + LAND_MARGIN_M;

export const landCheckDue = (last: ({ t: number } & XZ) | null, t: number, boat: XZ): boolean =>
    !last || t - last.t >= LAND_CHECK_S || dist(last, boat) >= LAND_CHECK_M;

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
```

- [ ] **Step 4: Run it to verify it passes**

Run: `npx vitest run src/lib/sim/stores/mapAnchor.test.ts`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/stores/mapAnchor.ts src/lib/sim/stores/mapAnchor.test.ts
git commit -m "map anchor: the session store, the anchored frame, the boat's geodetic position and the jump rules (too far, on land, the land-check cadence, silent anchoring at the first pose and on a simulator restart)"
```

---

### Task 2: The DEM height under a point, and the terrain's water level

**Files:**
- Create: `src/lib/sim/terrain/heightAt.ts`
- Test: `src/lib/sim/terrain/heightAt.test.ts`
- Modify: `src/lib/sim/terrain/active.ts` (a `terrainWaterLevel` store)
- Modify: `src/lib/sim/terrain/terrainLayer.ts:145-167` (publish the level)

**Interfaces:**
- Consumes: `TERRARIUM_URL`, `decodeTerrarium(r, g, b)`, `lonLatToTile(lonDeg, latDeg, z): { x; y; fx; fy }` (fx, fy: the pixel position in the 256-px tile), `tileUrl(template, z, x, y)` from `./sources`.
- Produces: `HEIGHT_ZOOM` (12); `bilinearHeight(h: ArrayLike<number>, size: number, fx: number, fy: number): number`; `type TileHeights = (z: number, x: number, y: number) => Promise<Float32Array>`; `fetchTileHeights: TileHeights`; `sampleHeightAt(latDeg: number, lonDeg: number, load?: TileHeights): Promise<number | null>`; `terrainWaterLevel: Writable<number | null>` (the DEM water level, m, at the location; null without terrain).

- [ ] **Step 1: Write the failing test** — `src/lib/sim/terrain/heightAt.test.ts`:

```ts
import { describe, expect, it, vi } from 'vitest';
import { bilinearHeight, sampleHeightAt, HEIGHT_ZOOM } from './heightAt';
import { lonLatToTile } from './sources';

describe('the DEM height under a point', () => {
    // A 4 × 4 tile whose height is 10 × its column + its row.
    const h = Float32Array.from({ length: 16 }, (_, i) => 10 * (i % 4) + Math.floor(i / 4));
    it('bilinear between the four pixel centres around the point, clamped to the tile', () => {
        expect(bilinearHeight(h, 4, 0.5, 0.5)).toBeCloseTo(0, 12);         // pixel (0, 0)'s centre
        expect(bilinearHeight(h, 4, 1.0, 0.5)).toBeCloseTo(5, 12);         // between columns 0 and 1
        expect(bilinearHeight(h, 4, 2.5, 3.0)).toBeCloseTo(22.5, 12);      // column 2, between rows 2 and 3
        expect(bilinearHeight(h, 4, 0, 0)).toBeCloseTo(0, 12);             // clamped at the corner
        expect(bilinearHeight(h, 4, 4, 4)).toBeCloseTo(33, 12);
    });
    it("reads the z12 tile holding the point, at the point's pixel; a tile is loaded once", async () => {
        const t = lonLatToTile(6.6, 46.45, HEIGHT_ZOOM);
        const flat = new Float32Array(256 * 256).fill(372);
        const load = vi.fn(async () => flat);
        expect(await sampleHeightAt(46.45, 6.6, load)).toBeCloseTo(372, 6);
        await sampleHeightAt(46.45, 6.6, load);
        expect(load).toHaveBeenCalledTimes(1);
        expect(load).toHaveBeenCalledWith(HEIGHT_ZOOM, t.x, t.y);
    });
    it('a tile that cannot be read gives null (the anchor counts it as water), and is retried next time', async () => {
        const load = vi.fn(async () => { throw new Error('terrarium 404'); });
        expect(await sampleHeightAt(10, 10, load)).toBeNull();
        expect(await sampleHeightAt(10, 10, load)).toBeNull();
        expect(load).toHaveBeenCalledTimes(2);
    });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npx vitest run src/lib/sim/terrain/heightAt.test.ts`
Expected: FAIL — `Failed to resolve import "./heightAt"`.

- [ ] **Step 3: Implement** — `src/lib/sim/terrain/heightAt.ts`:

```ts
// The DEM height (m) under a geodetic point: the z12 Terrarium tile the terrain streams (browser-
// cached; decoded once per tile here, the last few kept), bilinear between the four pixels around the
// point. null when the tile cannot be read (offline): the map anchor then counts the boat as on water.
import { TERRARIUM_URL, decodeTerrarium, lonLatToTile, tileUrl } from './sources';

export const HEIGHT_ZOOM = 12;
const TILE = 256;
const KEEP_TILES = 8;

/** Heights of a size × size tile (row-major), bilinear at the pixel position (fx, fy) — pixel centres
 *  at +0.5 — clamped to the tile. */
export function bilinearHeight(h: ArrayLike<number>, size: number, fx: number, fy: number): number {
    const px = fx - 0.5, py = fy - 0.5;
    const x0 = Math.floor(px), y0 = Math.floor(py), tx = px - x0, ty = py - y0;
    const c = (v: number) => Math.min(size - 1, Math.max(0, v));
    const at = (x: number, y: number) => h[c(y) * size + c(x)];
    const top = at(x0, y0) * (1 - tx) + at(x0 + 1, y0) * tx;
    const bottom = at(x0, y0 + 1) * (1 - tx) + at(x0 + 1, y0 + 1) * tx;
    return top * (1 - ty) + bottom * ty;
}

export type TileHeights = (z: number, x: number, y: number) => Promise<Float32Array>;

/** A Terrarium tile decoded to heights (browser: fetch, ImageBitmap, 2D canvas). */
export const fetchTileHeights: TileHeights = async (z, x, y) => {
    const res = await fetch(tileUrl(TERRARIUM_URL, z, x, y));
    if (!res.ok) throw new Error(`terrarium ${res.status}`);
    const bitmap = await createImageBitmap(await res.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
    const g = canvas.getContext('2d', { willReadFrequently: true })!;
    g.drawImage(bitmap, 0, 0);
    bitmap.close();
    const d = g.getImageData(0, 0, canvas.width, canvas.height).data;
    const out = new Float32Array(canvas.width * canvas.height);
    for (let i = 0; i < out.length; i++) out[i] = decodeTerrarium(d[4 * i], d[4 * i + 1], d[4 * i + 2]);
    return out;
};

const caches = new WeakMap<TileHeights, Map<string, Promise<Float32Array>>>();

export async function sampleHeightAt(latDeg: number, lonDeg: number, load: TileHeights = fetchTileHeights): Promise<number | null> {
    const t = lonLatToTile(lonDeg, latDeg, HEIGHT_ZOOM);
    let cache = caches.get(load);
    if (!cache) caches.set(load, (cache = new Map()));
    const key = `${t.x}/${t.y}`;
    let tile = cache.get(key);
    if (!tile) {
        tile = load(HEIGHT_ZOOM, t.x, t.y);
        cache.set(key, tile);
        if (cache.size > KEEP_TILES) cache.delete(cache.keys().next().value!);
    }
    try {
        return bilinearHeight(await tile, TILE, t.fx, t.fy);
    } catch {
        cache.delete(key);
        return null;
    }
}
```

  Add to `src/lib/sim/terrain/active.ts` (below `activeTerrain`):

```ts
/** The DEM water level (m) the terrain measured at the location (null without terrain): the map
 *  anchor's land check compares the DEM under the boat with it. */
export const terrainWaterLevel = writable<number | null>(null);
```

  In `src/lib/sim/terrain/terrainLayer.ts`, import it (`import { terrainWaterLevel } from './active';`) and publish the level the terrain is levelled to — replace `setLocation`'s promise handlers and `place`:

```ts
        sampleWaterLevel(latDeg, lonDeg, request.signal).then(
            (level) => this.place(request, altitudeM - level, level),
            (e) => {
                if ((e as { name?: string }).name === 'AbortError') return;
                console.warn('[terrain] water level unavailable, using the location altitude', e);
                this.place(request, 0, altitudeM);
            },
        );
    }

    /** Local y of the DEM = its height − the location altitude; lifted so the water level (m, published
     *  for the map anchor's land check) is y = 0. */
    private place(request: AbortController, lift: number, level: number): void {
        if (this.disposed || request !== this.request) return;
        this.lift.makeTranslation(0, lift, 0);
        this.group.matrix.multiplyMatrices(this.lift, this.frameInverse);
        this.group.matrixWorldNeedsUpdate = true;
        this.group.visible = true;
        terrainWaterLevel.set(level);
    }
```

  and in `dispose()`, after `this.disposed = true;`: `terrainWaterLevel.set(null);`.

- [ ] **Step 4: Run it to verify it passes, with the terrain tests**

Run: `npx vitest run src/lib/sim/terrain/`
Expected: PASS (the 3 new tests and the existing material / sources tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/terrain/heightAt.ts src/lib/sim/terrain/heightAt.test.ts src/lib/sim/terrain/active.ts src/lib/sim/terrain/terrainLayer.ts
git commit -m "terrain: the DEM height under a point (the z12 Terrarium tile, bilinear, a few tiles kept; null when unreadable) and the water level the terrain is levelled to, published for the map anchor"
```

---

### Task 3: The WASTED sequence and its overlay

**Files:**
- Create: `src/lib/sim/components/hud/wasted.ts`
- Test: `src/lib/sim/components/hud/wasted.test.ts`
- Create: `src/lib/sim/components/hud/WastedOverlay.svelte`
- Modify: `src/routes/viewer/+page.svelte` (mount the overlay)

**Interfaces:**
- Produces: `WASTED_FADE_IN`, `WASTED_HOLD`, `WASTED_FADE_OUT`, `WASTED_DURATION`; `wastedFrame(t: number): { grey: number; text: number }`; `wastedStart: Writable<number | null>` (the sequence's start, `performance.now()` ms, while showing); `triggerWasted(onJump: () => void, now?: number): boolean`; `cancelWasted(): void`; the `WastedOverlay` component (no props).

- [ ] **Step 1: Write the failing test** — `src/lib/sim/components/hud/wasted.test.ts`:

```ts
import { afterEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { WASTED_DURATION, WASTED_FADE_IN, cancelWasted, triggerWasted, wastedFrame, wastedStart } from './wasted';

describe('the WASTED sequence', () => {
    afterEach(() => { cancelWasted(); vi.useRealTimers(); });
    it('grey rises over 0.8 s, holds 1.5 s, falls over 0.8 s; the word lands as the grey completes', () => {
        expect(WASTED_DURATION).toBeCloseTo(3.1, 12);
        expect(wastedFrame(0)).toEqual({ grey: 0, text: 0 });
        expect(wastedFrame(0.4).grey).toBeCloseTo(0.5, 12);
        expect(wastedFrame(0.4).text).toBeCloseTo(0, 12);
        expect(wastedFrame(0.8)).toEqual({ grey: 1, text: 1 });
        expect(wastedFrame(2)).toEqual({ grey: 1, text: 1 });
        expect(wastedFrame(2.7).grey).toBeCloseTo(0.5, 12);
        expect(wastedFrame(3.1)).toEqual({ grey: 0, text: 0 });
    });
    it('the jump fires once, at full grey; requests while showing are ignored; it ends after 3.1 s', () => {
        vi.useFakeTimers();
        const jump = vi.fn();
        expect(triggerWasted(jump, 0)).toBe(true);
        expect(get(wastedStart)).toBe(0);
        vi.advanceTimersByTime(WASTED_FADE_IN * 1000 - 1);
        expect(jump).not.toHaveBeenCalled();
        expect(triggerWasted(jump, 500)).toBe(false);
        vi.advanceTimersByTime(1);
        expect(jump).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(WASTED_DURATION * 1000);
        expect(jump).toHaveBeenCalledTimes(1);
        expect(get(wastedStart)).toBeNull();
        expect(triggerWasted(jump, 4000)).toBe(true);                  // a new one after the end
    });
    it('cancelled mid-sequence (the Atmosphere sky unmounted): no jump, the overlay cleared', () => {
        vi.useFakeTimers();
        const jump = vi.fn();
        triggerWasted(jump, 0);
        vi.advanceTimersByTime(300);
        cancelWasted();
        vi.advanceTimersByTime(5000);
        expect(jump).not.toHaveBeenCalled();
        expect(get(wastedStart)).toBeNull();
    });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npx vitest run src/lib/sim/components/hud/wasted.test.ts`
Expected: FAIL — `Failed to resolve import "./wasted"`.

- [ ] **Step 3: Implement** — `src/lib/sim/components/hud/wasted.ts`:

```ts
// GTA V's "wasted" screen for the map anchor's jump (spec 2026-09-28-map-anchor-design.md §3): the
// screen greys over WASTED_FADE_IN, a dark band with a red "wasted" holds, then all fades back. The jump
// fires once at full grey (the terrain swap hidden); requests while it shows are ignored. Visual only.
import { get, writable } from 'svelte/store';

export const WASTED_FADE_IN = 0.8;
export const WASTED_HOLD = 1.5;
export const WASTED_FADE_OUT = 0.8;
export const WASTED_DURATION = WASTED_FADE_IN + WASTED_HOLD + WASTED_FADE_OUT;

/** The overlay t seconds into the sequence: the grey (desaturation) and the band + word opacity, 0 … 1. */
export function wastedFrame(t: number): { grey: number; text: number } {
    if (t <= 0 || t >= WASTED_DURATION) return { grey: 0, text: 0 };
    const down = Math.min(1, (WASTED_DURATION - t) / WASTED_FADE_OUT);
    const grey = Math.min(1, t / WASTED_FADE_IN, down);
    const text = Math.min(Math.max(0, (t - WASTED_FADE_IN / 2) / (WASTED_FADE_IN / 2)), down);
    return { grey, text };
}

/** The showing sequence's start (performance.now() ms), null otherwise. */
export const wastedStart = writable<number | null>(null);
let timers: ReturnType<typeof setTimeout>[] = [];

export function triggerWasted(onJump: () => void, now = performance.now()): boolean {
    if (get(wastedStart) !== null) return false;
    wastedStart.set(now);
    timers = [
        setTimeout(onJump, WASTED_FADE_IN * 1000),
        setTimeout(() => {
            timers = [];
            wastedStart.set(null);
        }, WASTED_DURATION * 1000),
    ];
    return true;
}

/** Stops a showing sequence without its jump. */
export function cancelWasted(): void {
    timers.forEach(clearTimeout);
    timers = [];
    wastedStart.set(null);
}
```

  `src/lib/sim/components/hud/WastedOverlay.svelte`:

```svelte
<!--
  The map anchor's jump, GTA V style (hud/wasted.ts): the screen greys, a dark band holds a red
  "wasted", then it all fades back. CSS over the canvas; visual only.
-->
<script lang="ts">
    import { wastedFrame, wastedStart } from './wasted';

    let grey = $state(0);
    let text = $state(0);

    $effect(() => {
        const start = $wastedStart;
        if (start === null) {
            grey = 0;
            text = 0;
            return;
        }
        let id = 0;
        const frame = () => {
            const f = wastedFrame((performance.now() - start) / 1000);
            grey = f.grey;
            text = f.text;
            id = requestAnimationFrame(frame);
        };
        id = requestAnimationFrame(frame);
        return () => cancelAnimationFrame(id);
    });
</script>

{#if grey > 0 || text > 0}
    <div class="absolute inset-0 z-30 pointer-events-none" style:backdrop-filter="grayscale({grey}) brightness({1 - 0.3 * grey})">
        <div class="absolute inset-x-0 top-1/2 -translate-y-1/2 flex justify-center py-5" style:background="rgba(0, 0, 0, {0.55 * text})">
            <span class="wasted" style:opacity={text}>wasted</span>
        </div>
    </div>
{/if}

<style>
    .wasted {
        font-family: Georgia, 'Times New Roman', serif;
        font-weight: 900;
        font-size: clamp(3rem, 9vw, 7rem);
        line-height: 1;
        color: #d0161b;
        -webkit-text-stroke: 2px #1a0000;
        text-shadow: 0 3px 10px rgba(0, 0, 0, 0.6);
    }
</style>
```

  In `src/routes/viewer/+page.svelte`, import it with the other HUD components (`import WastedOverlay from '$lib/sim/components/hud/WastedOverlay.svelte';`) and mount it right after the bottom-left actuator strip block:

```svelte
    <!-- The map anchor's jump (GTA V "wasted"), over everything but the panels' clicks -->
    <WastedOverlay />
```

  Run the Svelte autofixer on `WastedOverlay.svelte` and `+page.svelte` until it reports no issues.

- [ ] **Step 4: Run it to verify it passes**

Run: `npx vitest run src/lib/sim/components/hud/wasted.test.ts`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/hud/wasted.ts src/lib/sim/components/hud/wasted.test.ts src/lib/sim/components/hud/WastedOverlay.svelte src/routes/viewer/+page.svelte
git commit -m "hud: the WASTED screen (GTA V style: grey over 0.8 s, a dark band with a red \"wasted\" held 1.5 s, 0.8 s back; the jump once at full grey, repeat requests ignored, cancellable)"
```

---

### Task 4: The anchor in the Atmosphere sky

**Files:**
- Create: `src/lib/sim/components/MapAnchor.svelte`
- Modify: `src/lib/sim/components/AtmosphereSky.svelte:72` (the anchored frame), its template (mount `MapAnchor`)
- Modify: `README.md` (one line)

**Interfaces:**
- Consumes: Task 1 (`mapAnchor`, `anchorFrame`, `anchorStep`, `isOnLand`, `landCheckDue`, `worldToGeodetic`, `ANCHOR_LIMIT_M`, `AnchorTrack`, `XZ`); Task 2 (`sampleHeightAt`, `terrainWaterLevel`); Task 3 (`triggerWasted`, `cancelWasted`); `poseTracker.latestBoat(): { n; e; vn; ve } | null` (three → NED: n = −z, e = x); `location`, `environment` stores.
- Produces: the `MapAnchor` component (`frame: Matrix4` prop).

- [ ] **Step 1: Write `src/lib/sim/components/MapAnchor.svelte`**:

```svelte
<!--
  The map anchor (stores/mapAnchor.ts), renderless, under the Atmosphere sky: set to the boat silently
  at the first pose, on a location change and on a simulator restart; a jump behind the WASTED screen
  (hud/wasted.ts) when the boat is too far from it or on land — the DEM under it (terrain/heightAt.ts)
  more than 2 m above the location's water level, read every 2 s or 50 m with the terrain on.
  ?anchorlimit=<m> (dev) shortens the distance, to see the jump without sailing 15 km.
-->
<script lang="ts">
    import { useTask } from '@threlte/core';
    import { onDestroy } from 'svelte';
    import { get } from 'svelte/store';
    import type { Matrix4 } from 'three';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import { location } from '$lib/sim/stores/location';
    import { environment } from '$lib/sim/stores/environment';
    import { terrainWaterLevel } from '$lib/sim/terrain/active';
    import { sampleHeightAt } from '$lib/sim/terrain/heightAt';
    import { ANCHOR_LIMIT_M, anchorStep, isOnLand, landCheckDue, mapAnchor, worldToGeodetic, type AnchorTrack, type XZ } from '$lib/sim/stores/mapAnchor';
    import { cancelWasted, triggerWasted } from './hud/wasted';

    let { frame }: { frame: Matrix4 } = $props();

    const limit = Number(new URLSearchParams(globalThis.location?.search ?? '').get('anchorlimit')) || ANCHOR_LIMIT_M;
    const track: AnchorTrack = { anchored: false, prev: null };
    let lastCheck: ({ t: number } & XZ) | null = null;
    let checking = false;
    let clock = 0;

    const boat = (): XZ | null => {
        const b = poseTracker.latestBoat();
        return b ? { x: b.e, z: -b.n } : null;
    };
    const anchorAt = (p: XZ) => {
        mapAnchor.set({ x: p.x, z: p.z });
        lastCheck = null;
    };
    const jump = () => {
        const p = boat();
        if (p) anchorAt(p);
    };

    // A location change puts the boat at the new place (silently, at the next pose).
    $effect(() => {
        void [$location.latitudeDeg, $location.longitudeDeg, $location.altitudeM];
        track.anchored = false;
    });

    useTask((delta) => {
        clock += delta;
        const p = boat();
        const step = anchorStep(track, get(mapAnchor), p, limit);
        if (!p) return;
        if (step === 'anchor') return anchorAt(p);
        if (step === 'far') return void triggerWasted(jump);
        if (checking || !get(environment).terrain || get(terrainWaterLevel) === null || !landCheckDue(lastCheck, clock, p)) return;
        lastCheck = { t: clock, x: p.x, z: p.z };
        checking = true;
        const g = worldToGeodetic(frame, p);
        void sampleHeightAt(g.latDeg, g.lonDeg).then((ground) => {
            checking = false;
            if (isOnLand(ground, get(terrainWaterLevel))) triggerWasted(jump);
        });
    });

    onDestroy(cancelWasted);
</script>
```

  Run the Svelte autofixer on it until it reports no issues.

- [ ] **Step 2: Anchor the frame and mount it** — in `src/lib/sim/components/AtmosphereSky.svelte`, add the imports:

```ts
    import MapAnchor from './MapAnchor.svelte';
    import { anchorFrame, mapAnchor } from '$lib/sim/stores/mapAnchor';
```

  replace line 72:

```ts
    // The location sits at the map anchor (stores/mapAnchor.ts: the boat's start, moved by a jump when
    // it sails too far or onto land), not at the simulator's origin.
    const frame = $derived(anchorFrame(runtime.worldToECEF($location.latitudeDeg, $location.longitudeDeg, $location.altitudeM), $mapAnchor));
```

  and add at the top of the template, before `{#if $environment.terrain}`:

```svelte
<MapAnchor {frame} />
```

  Run the Svelte autofixer on `AtmosphereSky.svelte` until it reports no issues.

- [ ] **Step 3: README** — in `README.md`, at the end of the sentence that starts "The terrain streams real elevation" (line ≈ 60), add: `The map follows the boat: the location sits where the boat starts, and when it sails more than 15 km away or onto land the viewer re-anchors the map to put it back on the location's water, behind a GTA V style "wasted" screen (the simulator is never told).`

- [ ] **Step 4: Run the suite and the type check**

Run: `npx vitest run` then `npx svelte-check --threshold error`
Expected: all tests pass; svelte-check shows only the pre-existing errors (`Ranger.svelte`, `uplot-zoom.ts`).

- [ ] **Step 5: GPU check** — the dev server on port 5174 (not restarted), the scratchpad's `shoot.cjs` (HEADFUL=1, DEVHOOK=1):
  1. With the simulator's boat far from its origin (check with `steps-terr4.cjs`: the camera > 20 km from the origin), load `/viewer` (Atmosphere, High, cumulus, noon, terrain on, Lake Geneva): clouds and terrain are present (they were missing before this plan).
  2. Load `/viewer?anchorlimit=40`: within ~10 s the overlay shows — screenshots at ~0.4 s (half grey), ~1.5 s (grey, band, red "wasted"), ~4 s (back to colour) after it starts (poll `document.querySelector('.wasted')`); the scene behind at the last shot shows the terrain and clouds.
  3. No console errors in either run.

Expected: as listed; if the boat is near its origin at the time, step 1 is checked by moving the location's custom point instead (the anchor puts the boat at the location whatever the offset).

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/components/MapAnchor.svelte src/lib/sim/components/AtmosphereSky.svelte README.md
git commit -m "map anchor: the location sits at the anchor (the boat's start), re-anchored behind the WASTED screen when the boat sails more than 15 km away or onto land (the DEM under it more than 2 m above the location's water level); the simulator is never told"
```
