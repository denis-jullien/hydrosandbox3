# Google 3D Tiles Terrain Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Google Photorealistic 3D Tiles as a second terrain source (chosen in Graphics, key per browser), lit and clipped under the simulated sea, levelled on Google's sea at the location, with attribution and a fallback to the open-data terrain; plus a Valencia harbour location preset.

**Architecture:** A `GoogleTilesLayer` beside the existing `TerrainLayer` (both expose `group / setFrame / setLocation / update / dispose`); `Terrain.svelte` mounts the one `terrainLayerKind(...)` names. The tile material shares the terrain material's under-water discard, fade and mirror haze, minus the displacement. Settings and the layer's status live in small stores the UI reads without importing 3d-tiles-renderer. Follows takram's vanilla WebGPU example (three-geospatial, MIT): creased normals, Draco, tile compression, a lit node material.

**Tech Stack:** SvelteKit / Svelte 5 runes, TypeScript, three r186 (WebGPU, TSL), 3d-tiles-renderer 0.5.3, takram three-atmosphere (patched) / three-geospatial, vitest (+ happy-dom for components).

**Spec:** `docs/superpowers/specs/2026-09-30-google-3d-tiles-design.md`

## Global Constraints

- Work in the worktree `/tmp/claude-1000/-home-denis-chGit-fcs-webgui/c38e070d-b660-49e1-8983-7035681ea4f1/scratchpad/wt-g3d` on branch `google-3d-tiles` (run `npm ci` there first; it has no node_modules yet).
- No dependency changes: 3d-tiles-renderer stays 0.5.3; DRACOLoader and BufferGeometryUtils come from `three/examples/jsm`.
- The API key lives only in localStorage key `fcs-terrain-source`; never logged, never in a test fixture that looks real, never committed.
- While Google tiles are shown, the attribution overlay (Google logo + data credits) is visible.
- Clip: the existing `terrainUniforms.clipHeight` (0.3 m) — the Google material uses the same mask as the terrain.
- Draco decoders: `https://www.gstatic.com/draco/v1/decoders/`.
- Commit messages: one line, then the trailers `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`. Stage explicit files only (never `.gitignore`, `.mcp.json`, `.claude/`).
- Svelte components go through the Svelte MCP autofixer before commit.

## Review Focus

1. The API key edited while Google tiles stream → the old layer (and its session and timers) disposed, a new one started; a rejected new key falls back to open data — Task 6 (`terrainLayerKind`) and Task 5 (`dispose` stops levelling).
2. A location change while Google is active → the layer hidden until re-levelled at the new place — Task 5.
3. The sky switched to Classic (the terrain unmounts) → the Google status back to idle, no timer left — Task 5.
4. Tiles that never load (network down, quota) → after 20 s the layer shows unlevelled with a "sea level not found" status instead of staying hidden — Task 5.
5. A moored ship or pontoon under one sea probe → the median ignores it — Task 4.

---

### Task 1: Valencia harbour location preset

**Files:**
- Modify: `src/lib/sim/stores/location.ts:5-10`
- Test: `src/lib/sim/stores/location.test.ts`

**Interfaces:**
- Produces: `LocationPreset` includes `'valencia-harbour'`; `LOCATION_PRESETS['valencia-harbour'] = { latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 }`.

- [ ] **Step 1: Write the failing test** — append to `location.test.ts`:

```ts
describe('Valencia harbour', () => {
    it('is a preset at the commercial harbour, at sea level', () => {
        expect(LOCATION_PRESETS['valencia-harbour']).toEqual({ latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 });
        expect(parseLocation(JSON.stringify({ preset: 'valencia-harbour', latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 })).preset).toBe('valencia-harbour');
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/stores/location.test.ts` — Expected: FAIL (`LOCATION_PRESETS['valencia-harbour']` undefined).

- [ ] **Step 3: Implement** — in `location.ts`:

```ts
export type LocationPreset = 'lake-geneva' | 'mediterranean' | 'north-sea' | 'valencia-harbour';
export const LOCATION_PRESETS: Record<LocationPreset, { latitudeDeg: number; longitudeDeg: number; altitudeM: number }> = {
    'lake-geneva':   { latitudeDeg: 46.45, longitudeDeg: 6.60, altitudeM: 372 },
    'mediterranean': { latitudeDeg: 43.05, longitudeDeg: 5.90, altitudeM: 0 },   // off Cap Sicié (43.10 was ~1 km inland)
    'north-sea':     { latitudeDeg: 54.00, longitudeDeg: 7.00, altitudeM: 0 },
    'valencia-harbour': { latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 },   // the commercial port's basin
};
```

- [ ] **Step 4: Run it** — same command — Expected: PASS. The Graphics panel's location chips list the preset by itself ("valencia harbour").

- [ ] **Step 5: Commit** — `git add src/lib/sim/stores/location.ts src/lib/sim/stores/location.test.ts` and commit "location: Valencia commercial harbour preset" (with the trailers).

---

### Task 2: Terrain source settings

**Files:**
- Create: `src/lib/sim/stores/terrainSource.ts`
- Test: `src/lib/sim/stores/terrainSource.test.ts`

**Interfaces:**
- Produces:
  - `type TerrainSource = 'open' | 'google'`
  - `interface TerrainSourceState { source: TerrainSource; googleKey: string }`
  - `parseTerrainSource(raw: string | null): TerrainSourceState`
  - `createTerrainSource(storage: Pick<Storage, 'getItem' | 'setItem'> | null)` → `{ subscribe, setSource(s: TerrainSource), setGoogleKey(k: string) }`
  - `terrainSource` (the app's instance)
  - `terrainLayerKind(source: TerrainSource, googleKey: string, keyFailed: boolean): TerrainSource` — `'google'` only when chosen, a key is set and that key has not failed.

- [ ] **Step 1: Write the failing test** (`terrainSource.test.ts`):

```ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { createTerrainSource, parseTerrainSource, terrainLayerKind } from './terrainSource';

const memory = (initial: Record<string, string> = {}) => {
    const map = new Map(Object.entries(initial));
    return { map, getItem: (k: string) => map.get(k) ?? null, setItem: (k: string, v: string) => void map.set(k, v) };
};

describe('terrain source settings', () => {
    it('default: open data, no key', () => {
        expect(get(createTerrainSource(memory()))).toEqual({ source: 'open', googleKey: '' });
    });

    it('bad or unknown saved data falls back field by field', () => {
        expect(parseTerrainSource('not json')).toEqual({ source: 'open', googleKey: '' });
        expect(parseTerrainSource(JSON.stringify({ source: 'bing', googleKey: 42 }))).toEqual({ source: 'open', googleKey: '' });
        expect(parseTerrainSource(JSON.stringify({ source: 'google', googleKey: 'k' }))).toEqual({ source: 'google', googleKey: 'k' });
    });

    it('the source and the key (trimmed) are saved in this browser', () => {
        const s = memory();
        const t = createTerrainSource(s);
        t.setSource('google');
        t.setGoogleKey('  abc  ');
        expect(JSON.parse(s.map.get('fcs-terrain-source')!)).toEqual({ source: 'google', googleKey: 'abc' });
        expect(get(createTerrainSource(s))).toEqual({ source: 'google', googleKey: 'abc' });
    });

    it('Google tiles only when chosen, keyed, and that key has not failed', () => {
        expect(terrainLayerKind('open', 'abc', false)).toBe('open');
        expect(terrainLayerKind('google', '', false)).toBe('open');
        expect(terrainLayerKind('google', 'abc', true)).toBe('open');
        expect(terrainLayerKind('google', 'abc', false)).toBe('google');
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/stores/terrainSource.test.ts` — Expected: FAIL (module not found).

- [ ] **Step 3: Implement** (`terrainSource.ts`):

```ts
// Which terrain the viewer streams: the open data (AWS Terrarium elevation + aerial imagery) or Google's
// Photorealistic 3D Tiles, with the user's Google Maps Platform key — saved in this browser only.
import { writable } from 'svelte/store';

export type TerrainSource = 'open' | 'google';
export interface TerrainSourceState { source: TerrainSource; googleKey: string }

const KEY = 'fcs-terrain-source';
const DEFAULT: TerrainSourceState = { source: 'open', googleKey: '' };

export function parseTerrainSource(raw: string | null): TerrainSourceState {
    if (!raw) return DEFAULT;
    let v: Record<string, unknown>;
    try {
        v = JSON.parse(raw) ?? {};
    } catch {
        return DEFAULT;
    }
    return {
        source: v.source === 'google' ? 'google' : 'open',
        googleKey: typeof v.googleKey === 'string' ? v.googleKey : '',
    };
}

export function createTerrainSource(storage: Pick<Storage, 'getItem' | 'setItem'> | null) {
    let initial = DEFAULT;
    try {
        initial = parseTerrainSource(storage?.getItem(KEY) ?? null);
    } catch {
        initial = DEFAULT;
    }
    const store = writable<TerrainSourceState>(initial);
    store.subscribe((s) => {
        try {
            storage?.setItem(KEY, JSON.stringify(s));
        } catch {
            // storage blocked: the choice lasts the session
        }
    });
    return {
        subscribe: store.subscribe,
        setSource: (source: TerrainSource) => store.update((s) => ({ ...s, source })),
        setGoogleKey: (key: string) => store.update((s) => ({ ...s, googleKey: key.trim() })),
    };
}

export const terrainSource = createTerrainSource(typeof localStorage === 'undefined' ? null : localStorage);

/** The terrain to mount: Google's tiles when chosen, a key is set and that key has not failed (a
 *  rejected key, a failed session); the open data otherwise. */
export function terrainLayerKind(source: TerrainSource, googleKey: string, keyFailed: boolean): TerrainSource {
    return source === 'google' && googleKey !== '' && !keyFailed ? 'google' : 'open';
}
```

- [ ] **Step 4: Run it** — same command — Expected: PASS (4 tests).

- [ ] **Step 5: Commit** — `git add src/lib/sim/stores/terrainSource.ts src/lib/sim/stores/terrainSource.test.ts`, commit "terrain source: open data or Google 3D, the key saved per browser; which layer to mount".

---

### Task 3: The tile material (lit, clipped, faded, mirror-hazed)

**Files:**
- Modify: `src/lib/sim/terrain/material.ts` (extract the mask from `createSurface`, add `createTileMaterial`)
- Test: `src/lib/sim/terrain/material.test.ts`

**Interfaces:**
- Consumes: `terrainUniforms`, `setTerrainFade`, `terrainFade`, `mirrorHazeFor`, `cloudReceivedShadow` (all in material.ts / clouds).
- Produces: `createTileMaterial(map: Texture | null, transfer?: LuminanceTransfer): MeshStandardNodeMaterial` — a rough dielectric (roughness 1, metalness 0) with `map`, cloud shadows, the shared terrain mask (under-water discard + fade dither), `isTerrainMaterial` fade properties (so `setTerrainFade` drives it), mirror haze with `transfer`; no displacement, no custom normals.

- [ ] **Step 1: Write the failing test** — append to `material.test.ts` (it already imports `DataTexture, FloatType, LinearMipmapLinearFilter, RedFormat, Texture`, `vec3`, `cloudReceivedShadow`, `MeshStandardNodeMaterial`; add `createTileMaterial` to the import from `./material`):

```ts
describe('createTileMaterial (Google 3D tiles)', () => {
    it("is a lit rough dielectric on the tile's own texture, mipmapped", () => {
        const map = new Texture();
        const m = createTileMaterial(map);
        expect(m).toBeInstanceOf(MeshStandardNodeMaterial);
        expect(m.map).toBe(map);
        expect(map.minFilter).toBe(LinearMipmapLinearFilter);
        expect(m.roughness).toBe(1);
        expect(m.metalness).toBe(0);
        expect(m.receivedShadowNode).toBe(cloudReceivedShadow);
        expect(m.displacementMap).toBeNull();
    });

    it("shares the terrain's under-water discard and fade (one mask node), and fades with it", () => {
        const tile = createTileMaterial(null);
        const terrain = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(tile.maskNode).toBe(terrain.maskNode);
        setTerrainFade(tile, 0.5, 0);
        expect(terrainFade(tile)).toEqual({ fadeIn: 0.5, fadeOut: 0, active: 1 });
    });

    it("the water's mirror hazes it as the terrain (with takram's transfer)", () => {
        const transfer = () => ({ transmittance: vec3(1), luminance: vec3(0) });
        expect(createTileMaterial(null, transfer).outputNode).not.toBeNull();
        expect(createTileMaterial(null).outputNode).toBeNull();
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/terrain/material.test.ts` — Expected: FAIL (`createTileMaterial` is not exported).

- [ ] **Step 3: Implement** — in `material.ts`:
  1. Move the mask out of `createSurface` into a shared builder, and use it there:

```ts
/** The under-water discard (our water covers it within its reach) and the tile fade's dither, for every
 *  terrain tile material — Terrarium's and Google's share one node. */
function createTerrainMask(): N {
    const u = terrainUniforms;
    const underWater = positionWorld.y.lessThan(u.clipHeight)
        .and(length(positionWorld.xz.sub(u.centre.xz)).lessThan(u.waterRadius));
    const fadeIn: N = materialReference('terrainFadeIn', 'float');
    const fadeOut: N = materialReference('terrainFadeOut', 'float');
    const fadeActive: N = materialReference('terrainFadeActive', 'float');
    const dither = fadeDither();
    const faded = fadeActive.greaterThan(0.5).and(dither.greaterThanEqual(fadeIn).or(dither.lessThan(fadeOut)));
    return underWater.or(faded).not();
}
let terrainMask: N | null = null;
const sharedMask = (): N => (terrainMask ??= createTerrainMask());
```

  and in `createSurface`, replace the block from `const u = terrainUniforms;` through `const maskNode = underWater.or(faded).not();` with `const maskNode = sharedMask();`.
  2. Add, after `createTerrainMaterial`:

```ts
/** A Google 3D tile's material (takram's example lights them too): its texture on a rough dielectric lit
 *  by the scene (takram's AtmosphereLight: the sim's sun and sky), receiving the cloud shadows, clipped
 *  under our water and faded as the terrain, mirror-hazed; no displacement (the mesh is the shape). */
export function createTileMaterial(map: Texture | null, transfer?: LuminanceTransfer): MeshStandardNodeMaterial {
    const m = new MeshStandardNodeMaterial({ roughness: 1, metalness: 0 }) as TerrainMaterial;
    m.name = 'Terrain tile';
    if (map) {
        map.generateMipmaps = true;
        map.minFilter = LinearMipmapLinearFilter;
        map.anisotropy = TERRAIN_ANISOTROPY;
        map.needsUpdate = true;
        m.map = map;
    } else m.color.setHex(TERRAIN_FALLBACK_COLOR);
    m.receivedShadowNode = cloudReceivedShadow;
    m.isTerrainMaterial = true;
    m.terrainTexel = new Vector2();          // unused here (no height grid)
    m.terrainFadeIn = 1;
    m.terrainFadeOut = 0;
    m.terrainFadeActive = 0;
    m.maskNode = sharedMask();
    m.outputNode = transfer ? mirrorHazeFor(transfer) : null;
    return m;
}
```

- [ ] **Step 4: Run it** — `npx vitest run src/lib/sim/terrain/` — Expected: PASS (the new tests and every existing terrain test).

- [ ] **Step 5: Commit** — `git add src/lib/sim/terrain/material.ts src/lib/sim/terrain/material.test.ts`, commit "terrain: a tile material for Google 3D tiles (lit, the terrain's under-water discard, fade and mirror haze; one shared mask)".

---

### Task 4: Levelling on Google's sea

**Files:**
- Create: `src/lib/sim/terrain/googleLevel.ts`
- Test: `src/lib/sim/terrain/googleLevel.test.ts`

**Interfaces:**
- Produces:
  - `SEA_PROBES: readonly (readonly [number, number])[]` — local (x, z) m around the location: `[0,0], [30,0], [-30,0], [0,30], [0,-30]`
  - `MIN_SEA_HITS = 3`
  - `seaLiftFrom(hits: readonly number[]): number | null` — minus the median hit height; null below `MIN_SEA_HITS`.

- [ ] **Step 1: Write the failing test** (`googleLevel.test.ts`):

```ts
import { describe, expect, it } from 'vitest';
import { MIN_SEA_HITS, SEA_PROBES, seaLiftFrom } from './googleLevel';

describe("levelling on Google's sea", () => {
    it('lifts by minus the median sea height (the geoid-to-ellipsoid gap, ~50 m at Valencia)', () => {
        expect(seaLiftFrom([49.6, 49.8, 49.7])).toBeCloseTo(-49.7, 9);
        expect(seaLiftFrom([49.6, 49.8, 49.7, 49.9])).toBeCloseTo(-49.75, 9);
    });

    it('a moored ship under one probe does not lift the sea (the median ignores it)', () => {
        expect(seaLiftFrom([49.7, 61.0, 49.7, 49.6, 49.8])).toBeCloseTo(-49.7, 9);
    });

    it('too few hits: no lift yet', () => {
        expect(MIN_SEA_HITS).toBe(3);
        expect(seaLiftFrom([49.7, 49.8])).toBeNull();
        expect(seaLiftFrom([])).toBeNull();
    });

    it('probes the location and four points 30 m around it', () => {
        expect(SEA_PROBES).toEqual([[0, 0], [30, 0], [-30, 0], [0, 30], [0, -30]]);
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/terrain/googleLevel.test.ts` — Expected: FAIL (module not found).

- [ ] **Step 3: Implement** (`googleLevel.ts`):

```ts
// Google's 3D tiles are placed by ellipsoid height; our water is at y = 0 at the location. Rays cast
// straight down at the location and four points around it (all over water: the vessel floats there)
// find Google's sea; the median of the hits (a moored ship under one probe is ignored) is lifted to 0.

/** Local (x, z), m, of the sea probes around the location. */
export const SEA_PROBES: readonly (readonly [number, number])[] = [[0, 0], [30, 0], [-30, 0], [0, 30], [0, -30]];
export const MIN_SEA_HITS = 3;

/** The lift putting Google's sea at y = 0: minus the median of the probes' hit heights (local y at
 *  lift 0); null with fewer than MIN_SEA_HITS hits. */
export function seaLiftFrom(hits: readonly number[]): number | null {
    if (hits.length < MIN_SEA_HITS) return null;
    const s = [...hits].sort((a, b) => a - b);
    const mid = s.length >> 1;
    const median = s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
    return -median;
}
```

- [ ] **Step 4: Run it** — same command — Expected: PASS (4 tests).

- [ ] **Step 5: Commit** — `git add src/lib/sim/terrain/googleLevel.ts src/lib/sim/terrain/googleLevel.test.ts`, commit "terrain: levelling on Google's sea (median of five probes)".

---

### Task 5: GoogleTilesLayer

**Files:**
- Create: `src/lib/sim/terrain/googleState.ts` (status + attributions stores: no 3d-tiles import)
- Create: `src/lib/sim/terrain/googleTilesLayer.ts`
- Modify: `src/lib/sim/terrain/terrainLayer.ts` (export `createFadePlugin`, `sampleWaterLevel` is already exported)
- Test: `src/lib/sim/terrain/googleTilesLayer.test.ts`

**Interfaces:**
- Consumes: `createTileMaterial` (Task 3), `SEA_PROBES`, `seaLiftFrom` (Task 4), `createFadePlugin`, `sampleWaterLevel` (terrainLayer.ts), `terrainWaterLevel` (active.ts), `TERRAIN_LAYER`.
- Produces:
  - `googleState.ts`: `type GoogleTilesStatus = { state: 'idle' } | { state: 'loading' } | { state: 'streaming' } | { state: 'unlevelled' } | { state: 'error'; message: string }`; `googleTilesStatus: Writable<GoogleTilesStatus>`; `googleAttributions: Writable<string>`.
  - `googleTilesLayer.ts`: `GOOGLE_TILES_URL`, `type SeaProbe = (group: Object3D, x: number, z: number) => number | null`, `raycastSea: SeaProbe`, `class GoogleTilesLayer { constructor(apiKey: string, options?: { transfer?: LuminanceTransfer; probe?: SeaProbe; now?: () => number }); readonly tiles; get group(); setFrame(worldToECEF: Matrix4); setLocation(latDeg, lonDeg, altitudeM); update(camera, renderer); dispose() }`.

- [ ] **Step 1: Write the failing test** (`googleTilesLayer.test.ts`):

```ts
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { Matrix4 } from 'three';
import { GoogleTilesLayer } from './googleTilesLayer';
import { googleTilesStatus } from './googleState';

describe('GoogleTilesLayer', () => {
    // The tile plugins create a canvas at construction (Node has none; nothing is drawn here).
    beforeAll(() => vi.stubGlobal('OffscreenCanvas', class { width = 1; height = 1; getContext() { return null; } }));
    afterEach(() => {
        vi.useRealTimers();
        vi.restoreAllMocks();
    });
    const quiet = () => {
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        vi.spyOn(console, 'error').mockImplementation(() => {});
        vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 503 }));
    };

    it("signs in to Google's tiles with the key, and loads", () => {
        quiet();
        const layer = new GoogleTilesLayer('test-key');
        const auth = layer.tiles.getPluginByName('GOOGLE_CLOUD_AUTH_PLUGIN') as { apiToken: string } | null;
        expect(auth?.apiToken).toBe('test-key');
        expect(get(googleTilesStatus)).toEqual({ state: 'loading' });
        layer.dispose();
        expect(get(googleTilesStatus)).toEqual({ state: 'idle' });
    });

    it('a failed root tileset (a rejected key) is an error with its reason', () => {
        quiet();
        const layer = new GoogleTilesLayer('bad-key');
        layer.tiles.dispatchEvent({ type: 'load-error', tile: null, error: new Error('403 Forbidden'), url: '' } as never);
        expect(get(googleTilesStatus)).toEqual({ state: 'error', message: '403 Forbidden' });
        layer.dispose();
    });

    it('stays hidden until the sea is found, then lifts it to y = 0 and shows', () => {
        quiet();
        vi.useFakeTimers();
        let sea: number | null = null;
        const layer = new GoogleTilesLayer('k', { probe: () => sea });
        layer.setFrame(new Matrix4());
        layer.setLocation(39.43874, -0.31333, 0);
        vi.advanceTimersByTime(1000);
        expect(layer.group.visible).toBe(false);
        sea = 49.7;
        vi.advanceTimersByTime(1000);
        expect(layer.group.visible).toBe(true);
        expect(layer.group.matrix.elements[13]).toBeCloseTo(-49.7, 9);
        expect(get(googleTilesStatus)).toEqual({ state: 'streaming' });
        layer.dispose();
    });

    it('a location change hides it until re-levelled there', () => {
        quiet();
        vi.useFakeTimers();
        const layer = new GoogleTilesLayer('k', { probe: () => 49.7 });
        layer.setFrame(new Matrix4());
        layer.setLocation(39.43874, -0.31333, 0);
        vi.advanceTimersByTime(1000);
        expect(layer.group.visible).toBe(true);
        layer.setLocation(43.05, 5.9, 0);
        expect(layer.group.visible).toBe(false);
        vi.advanceTimersByTime(1000);
        expect(layer.group.visible).toBe(true);
        layer.dispose();
    });

    it('no sea after 20 s: shown unlevelled, said so', () => {
        quiet();
        vi.useFakeTimers();
        let t = 0;
        const layer = new GoogleTilesLayer('k', { probe: () => null, now: () => t });
        layer.setFrame(new Matrix4());
        layer.setLocation(39.43874, -0.31333, 0);
        t = 21000;
        vi.advanceTimersByTime(1000);
        expect(layer.group.visible).toBe(true);
        expect(get(googleTilesStatus)).toEqual({ state: 'unlevelled' });
        layer.dispose();
    });

    it('a frame change re-places it at once with the lift it has; dispose stops levelling', () => {
        quiet();
        vi.useFakeTimers();
        const probe = vi.fn(() => 49.7);
        const layer = new GoogleTilesLayer('k', { probe });
        layer.setFrame(new Matrix4());
        layer.setLocation(39.43874, -0.31333, 0);
        vi.advanceTimersByTime(1000);
        const b = new Matrix4().makeTranslation(-5000, 0, 800);
        layer.setFrame(b);
        const expected = new Matrix4().makeTranslation(0, -49.7, 0).multiply(b.clone().invert());
        expect(layer.group.matrix.elements.every((v, i) => Math.abs(v - expected.elements[i]) < 1e-6)).toBe(true);
        layer.setLocation(43.05, 5.9, 0);
        layer.dispose();
        const calls = probe.mock.calls.length;
        vi.advanceTimersByTime(5000);
        expect(probe.mock.calls.length).toBe(calls);
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/terrain/googleTilesLayer.test.ts` — Expected: FAIL (modules not found).

- [ ] **Step 3: Implement**
  1. `googleState.ts`:

```ts
// The Google tiles layer's status and attributions — a tiny module the UI reads without pulling in
// 3d-tiles-renderer (as active.ts for the terrain group).
import { writable } from 'svelte/store';

export type GoogleTilesStatus =
    | { state: 'idle' }
    | { state: 'loading' }
    | { state: 'streaming' }
    | { state: 'unlevelled' }
    | { state: 'error'; message: string };

export const googleTilesStatus = writable<GoogleTilesStatus>({ state: 'idle' });
/** Google's data credits for the tiles in view ('' when none): shown with the Google logo. */
export const googleAttributions = writable<string>('');
```

  2. In `terrainLayer.ts`, export the fade plugin factory: change `function createFadePlugin(): unknown {` to `export function createFadePlugin(): unknown {`.
  3. `googleTilesLayer.ts`:

```ts
// Google's Photorealistic 3D Tiles as the terrain (the terrain source 'google'), as takram's vanilla
// WebGPU example (three-geospatial, MIT) renders them under their atmosphere: signed in with the user's
// key, Draco-decoded, compressed, creased normals (the tiles carry none), our lit tile material (the
// terrain's under-water discard, fade and mirror haze). Placed in the local frame and lifted so Google's
// sea at the location is our water plane (y = 0): hidden until the sea probes find it.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Raycaster, Vector3, type Camera, type Material, type Mesh, type Object3D } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import { toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { TilesRenderer } from '3d-tiles-renderer';
import * as tilesPlugins from '3d-tiles-renderer/plugins';
import { createTileMaterial, type LuminanceTransfer } from './material';
import { createFadePlugin, sampleWaterLevel } from './terrainLayer';
import { terrainWaterLevel } from './active';
import { googleAttributions, googleTilesStatus } from './googleState';
import { SEA_PROBES, seaLiftFrom } from './googleLevel';
import { TERRAIN_LAYER } from '$lib/sim/layers';

const { GoogleCloudAuthPlugin, GLTFExtensionsPlugin, TileCompressionPlugin } = tilesPlugins as any;

export const GOOGLE_TILES_URL = 'https://tile.googleapis.com/v1/3dtiles/root.json';
const DRACO_DECODERS = 'https://www.gstatic.com/draco/v1/decoders/';
const CREASE_ANGLE = (30 * Math.PI) / 180;
const LEVEL_EVERY_MS = 1000;
const LEVEL_GIVE_UP_MS = 20000;
const ATTRIBUTIONS_EVERY_MS = 500;

/** Google's sea height (local y) under (x, z), or null where no tile is hit. */
export type SeaProbe = (group: Object3D, x: number, z: number) => number | null;
const down = new Vector3(0, -1, 0);
export const raycastSea: SeaProbe = (group, x, z) => {
    group.updateWorldMatrix(true, true);
    const hit = new Raycaster(new Vector3(x, 5000, z), down, 0, 10000).intersectObject(group, true)[0];
    return hit ? hit.point.y : null;
};

let draco: DRACOLoader | null = null;
const dracoLoader = () => (draco ??= new DRACOLoader().setDecoderPath(DRACO_DECODERS));

/** Every tile mesh: creased normals, our lit material in place of the glTF one (which is disposed). */
class TileMaterialPlugin {
    readonly name = 'FCS_TILE_MATERIAL';
    constructor(private readonly transfer?: LuminanceTransfer) {}
    processTileModel(scene: Object3D): void {
        scene.traverse((o) => {
            const mesh = o as Mesh;
            if (!(mesh as { isMesh?: boolean }).isMesh) return;
            const geometry = mesh.geometry;
            mesh.geometry = toCreasedNormals(geometry, CREASE_ANGLE);
            if (mesh.geometry !== geometry) geometry.dispose();
            const old = mesh.material as Material & { map?: any };
            mesh.material = createTileMaterial(old.map ?? null, this.transfer);
            old.map = null;
            old.dispose();
            mesh.castShadow = false;
            mesh.receiveShadow = true;
            mesh.layers.enable(TERRAIN_LAYER);
        });
    }
}

export class GoogleTilesLayer {
    readonly tiles: TilesRenderer;
    private readonly frameInverse = new Matrix4();
    private readonly lift = new Matrix4();
    private readonly probe: (group: Object3D, x: number, z: number) => number | null;
    private readonly now: () => number;
    private camera: Camera | null = null;
    private placedLift: number | null = null;
    private levelTimer: ReturnType<typeof setInterval> | null = null;
    private levelSince = 0;
    private lastAttributions = 0;
    private request: AbortController | null = null;

    constructor(apiKey: string, options: { transfer?: LuminanceTransfer; probe?: SeaProbe; now?: () => number } = {}) {
        this.probe = options.probe ?? raycastSea;
        this.now = options.now ?? (() => performance.now());
        this.tiles = new TilesRenderer(GOOGLE_TILES_URL);
        this.tiles.registerPlugin(new GoogleCloudAuthPlugin({ apiToken: apiKey, autoRefreshToken: true, useRecommendedSettings: true }));
        this.tiles.registerPlugin(new GLTFExtensionsPlugin({ dracoLoader: dracoLoader() }));
        this.tiles.registerPlugin(new TileCompressionPlugin());
        this.tiles.registerPlugin(new TileMaterialPlugin(options.transfer) as never);
        this.tiles.registerPlugin(createFadePlugin() as never);
        this.tiles.addEventListener('load-error', (e: any) => {
            if (e.tile !== null) return;           // one tile failing is the renderer's business
            googleTilesStatus.set({ state: 'error', message: e.error instanceof Error ? e.error.message : String(e.error) });
        });
        this.group.matrixAutoUpdate = false;
        this.group.visible = false;               // until levelled
        googleTilesStatus.set({ state: 'loading' });
        googleAttributions.set('');
    }

    get group(): Object3D {
        return this.tiles.group;
    }

    setFrame(worldToECEF: Matrix4): void {
        this.frameInverse.copy(worldToECEF).invert();
        this.applyPlacement(this.placedLift ?? 0);
    }

    /** The location: hidden and re-levelled there; the DEM water level published for the map anchor's
     *  land check, as the open-data terrain does. */
    setLocation(latDeg: number, lonDeg: number, altitudeM: number): void {
        this.placedLift = null;
        this.group.visible = false;
        this.applyPlacement(0);
        this.startLevelling();
        this.request?.abort();
        const request = new AbortController();
        this.request = request;
        terrainWaterLevel.set(null);
        sampleWaterLevel(latDeg, lonDeg, request.signal).then(
            (level) => request === this.request && terrainWaterLevel.set(level),
            (e) => {
                if ((e as { name?: string }).name !== 'AbortError' && request === this.request) terrainWaterLevel.set(altitudeM);
            },
        );
    }

    private startLevelling(): void {
        if (this.levelTimer) clearInterval(this.levelTimer);
        this.levelSince = this.now();
        this.levelTimer = setInterval(() => this.tryLevel(), LEVEL_EVERY_MS);
    }

    private tryLevel(): void {
        const hits = SEA_PROBES.map(([x, z]) => this.probe(this.group, x, z)).filter((h): h is number => h !== null);
        const lift = seaLiftFrom(hits);
        if (lift !== null) {
            this.placedLift = lift;
            this.applyPlacement(lift);
            this.group.visible = true;
            this.stopLevelling();
            googleTilesStatus.update((s) => (s.state === 'error' ? s : { state: 'streaming' }));
        } else if (this.now() - this.levelSince > LEVEL_GIVE_UP_MS) {
            this.placedLift = 0;
            this.group.visible = true;
            this.stopLevelling();
            googleTilesStatus.update((s) => (s.state === 'error' ? s : { state: 'unlevelled' }));
        }
    }

    private stopLevelling(): void {
        if (this.levelTimer) clearInterval(this.levelTimer);
        this.levelTimer = null;
    }

    private applyPlacement(lift: number): void {
        this.lift.makeTranslation(0, lift, 0);
        this.group.matrix.multiplyMatrices(this.lift, this.frameInverse);
        this.group.matrixWorldNeedsUpdate = true;
    }

    update(camera: Camera, renderer: WebGPURenderer): void {
        if (camera !== this.camera) {
            if (this.camera) this.tiles.deleteCamera(this.camera);
            this.tiles.setCamera(camera);
            this.camera = camera;
        }
        camera.updateMatrixWorld();
        this.tiles.setResolutionFromRenderer(camera, renderer as never);
        this.tiles.update();
        const t = this.now();
        if (t - this.lastAttributions > ATTRIBUTIONS_EVERY_MS) {
            this.lastAttributions = t;
            const text = this.tiles.getAttributions().filter((a: any) => a.type === 'string').map((a: any) => a.value).join(' ');
            googleAttributions.set(text);
        }
    }

    dispose(): void {
        this.stopLevelling();
        this.request?.abort();
        terrainWaterLevel.set(null);
        googleTilesStatus.set({ state: 'idle' });
        googleAttributions.set('');
        this.group.removeFromParent();
        this.tiles.dispose();
    }
}
```

- [ ] **Step 4: Run it** — `npx vitest run src/lib/sim/terrain/` — Expected: PASS (6 new tests, the existing terrain tests unchanged). If constructing the renderer in Node throws in a plugin (a canvas or worker), stub it in the test's `beforeAll` as the terrain test stubs `OffscreenCanvas`, and note the stub in the test.

- [ ] **Step 5: Commit** — `git add src/lib/sim/terrain/googleState.ts src/lib/sim/terrain/googleTilesLayer.ts src/lib/sim/terrain/googleTilesLayer.test.ts src/lib/sim/terrain/terrainLayer.ts`, commit "terrain: GoogleTilesLayer (Google's 3D tiles as takram's example: signed in, Draco, compression, creased normals, our lit tile material; levelled on their sea; status and attributions)".

---

### Task 6: Mount the chosen terrain (with fallback)

**Files:**
- Modify: `src/lib/sim/components/Terrain.svelte`

**Interfaces:**
- Consumes: `terrainSource`, `terrainLayerKind` (Task 2), `GoogleTilesLayer` (Task 5), `googleTilesStatus` (Task 5), `TerrainLayer` (existing).
- Produces: the mounted layer follows `terrainLayerKind(source, googleKey, failedKey === googleKey)`; a Google error marks that key failed (open data mounts); a new key retries.

- [ ] **Step 1: Implement** — replace `Terrain.svelte`'s script with:

```svelte
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { untrack } from 'svelte';
    import type { Matrix4 } from 'three';
    import { TerrainLayer } from '$lib/sim/terrain/terrainLayer';
    import { GoogleTilesLayer } from '$lib/sim/terrain/googleTilesLayer';
    import { googleTilesStatus } from '$lib/sim/terrain/googleState';
    import { terrainUniforms, type LuminanceTransfer } from '$lib/sim/terrain/material';
    import { location } from '$lib/sim/stores/location';
    import { terrainLayerKind, terrainSource } from '$lib/sim/stores/terrainSource';
    import { activeTerrain } from '$lib/sim/terrain/active';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';

    let { frame, atmosphere }: { frame: Matrix4; atmosphere: AtmosphereRuntime } = $props();
    const { scene, camera, renderer } = useThrelte();
    // The runtime is fixed for the Atmosphere sky's life (it remounts on a sky switch).
    const transfer = untrack(() => atmosphere).luminanceTransfer as LuminanceTransfer;

    // A Google key that failed (rejected, no session) mounts the open data until the key changes.
    let failedKey = $state<string | null>(null);
    $effect(() => {
        if ($googleTilesStatus.state === 'error') failedKey = untrack(() => $terrainSource.googleKey);
    });
    const kind = $derived(terrainLayerKind($terrainSource.source, $terrainSource.googleKey, failedKey === $terrainSource.googleKey));
    const googleKey = $derived($terrainSource.googleKey);

    type Layer = TerrainLayer | GoogleTilesLayer;
    let layer: Layer | null = null;
    // The layer the source names: made, placed (frame, location), shown; disposed when it changes.
    $effect(() => {
        const next: Layer = kind === 'google' ? new GoogleTilesLayer(googleKey, { transfer }) : new TerrainLayer(transfer);
        layer = next;
        scene.add(next.group);
        activeTerrain.set(next.group);
        untrack(() => {
            next.setFrame(frame);
            const l = $location;
            next.setLocation(l.latitudeDeg, l.longitudeDeg, l.altitudeM);
        });
        return () => {
            activeTerrain.set(null);
            next.dispose();
            if (layer === next) layer = null;
        };
    });
    // The frame (it moves with the map anchor) re-places the terrain at once; the location re-levels it.
    $effect(() => layer?.setFrame(frame));
    $effect(() => {
        const l = $location;
        untrack(() => layer?.setLocation(l.latitudeDeg, l.longitudeDeg, l.altitudeM));
    });

    useTask(() => {
        const cam = camera.current;
        if (!cam || !layer) return;
        cam.getWorldPosition(terrainUniforms.centre.value);
        layer.update(cam, renderer as never);
    });
</script>
```

  Keep the component's header comment, extended with one line: "The source (Graphics → terrain: open data | Google 3D) picks the layer; a failed Google key falls back to the open data until the key changes."

- [ ] **Step 2: Autofix** — run the Svelte MCP autofixer on `Terrain.svelte` until no issues (the `$effect` suggestions about calling functions are the layer lifecycle — external objects — and stand).

- [ ] **Step 3: Verify** — `npx vitest run src/lib/sim` — Expected: PASS; `npx svelte-check --threshold error` — Expected: only the 7 pre-existing errors (in 2 unrelated files).

- [ ] **Step 4: Commit** — `git add src/lib/sim/components/Terrain.svelte`, commit "terrain: mount the chosen source (Google 3D or open data), a failed key falling back to open data until it changes".

---

### Task 7: Google attribution overlay

**Files:**
- Create: `src/lib/sim/components/hud/GoogleAttribution.svelte`
- Modify: `src/lib/sim/components/ViewerPanel.svelte` (mount it bottom-right)
- Test: `src/lib/sim/components/hud/GoogleAttribution.svelte.test.ts`

**Interfaces:**
- Consumes: `googleAttributions`, `googleTilesStatus` (Task 5).
- Produces: an overlay shown while the status is `streaming` or `unlevelled`: the Google logo image (`https://maps.gstatic.com/mapfiles/api-3/images/google_white5_hdpi.png`, alt "Google") and the credits text.

- [ ] **Step 1: Write the failing test** (`GoogleAttribution.svelte.test.ts`):

```ts
// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import GoogleAttribution from './GoogleAttribution.svelte';
import { googleAttributions, googleTilesStatus } from '$lib/sim/terrain/googleState';

afterEach(() => {
    googleTilesStatus.set({ state: 'idle' });
    googleAttributions.set('');
    document.body.replaceChildren();
});

describe('GoogleAttribution', () => {
    it("shows Google's logo and the credits while their tiles are shown, nothing otherwise", () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(GoogleAttribution, { target });
        flushSync();
        expect(target.querySelector('img')).toBeNull();
        googleTilesStatus.set({ state: 'streaming' });
        googleAttributions.set('Data SIO, NOAA; Imagery ©2026 Airbus');
        flushSync();
        expect(target.querySelector('img')?.getAttribute('alt')).toBe('Google');
        expect(target.textContent).toContain('Imagery ©2026 Airbus');
        googleTilesStatus.set({ state: 'error', message: 'x' });
        flushSync();
        expect(target.querySelector('img')).toBeNull();
        unmount(c);
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/components/hud/GoogleAttribution.svelte.test.ts` — Expected: FAIL (component not found).

- [ ] **Step 3: Implement** (`GoogleAttribution.svelte`):

```svelte
<!--
  GoogleAttribution — while Google's 3D tiles are shown, their logo and data credits, as the Map Tiles
  terms require (bottom-right of the viewer: the Actuators card holds the bottom-left).
-->
<script lang="ts">
    import { googleAttributions, googleTilesStatus } from '$lib/sim/terrain/googleState';

    const LOGO = 'https://maps.gstatic.com/mapfiles/api-3/images/google_white5_hdpi.png';
    const shown = $derived($googleTilesStatus.state === 'streaming' || $googleTilesStatus.state === 'unlevelled');
</script>

{#if shown}
    <div class="pointer-events-none flex max-w-[60%] items-end gap-2 rounded bg-slate-900/55 px-2 py-1 text-[10px] leading-tight text-slate-100">
        <img src={LOGO} alt="Google" class="h-4 w-auto" />
        {#if $googleAttributions}<span>{$googleAttributions}</span>{/if}
    </div>
{/if}
```

  In `ViewerPanel.svelte`, import it (`import GoogleAttribution from '$lib/sim/components/hud/GoogleAttribution.svelte';`) and add after the bottom-left actuator block:

```svelte
    <!-- Bottom-right: Google's attribution while their 3D tiles are the terrain -->
    <div class="absolute right-3 bottom-3 z-10">
        <GoogleAttribution />
    </div>
```

  and add `bottom-right  GoogleAttribution (Google 3D tiles' logo and credits)` to the layout list in its header comment.

- [ ] **Step 4: Run it** — same command — Expected: PASS; run the autofixer on both Svelte files.

- [ ] **Step 5: Commit** — `git add src/lib/sim/components/hud/GoogleAttribution.svelte src/lib/sim/components/hud/GoogleAttribution.svelte.test.ts src/lib/sim/components/ViewerPanel.svelte`, commit "viewer: Google's logo and data credits while their 3D tiles are the terrain".

---

### Task 8: Graphics panel — terrain source, key, status

**Files:**
- Create: `src/lib/sim/components/hud/TerrainSourceControls.svelte`
- Modify: `src/lib/sim/components/hud/GraphicsPanel.svelte` (render it under the terrain chip)
- Test: `src/lib/sim/components/hud/TerrainSourceControls.svelte.test.ts`

**Interfaces:**
- Consumes: `terrainSource` (Task 2), `googleTilesStatus` (Task 5).
- Produces: `terrainStatusText(status: GoogleTilesStatus, key: string): string` exported from the component's module script; the controls.

- [ ] **Step 1: Write the failing test** (`TerrainSourceControls.svelte.test.ts`):

```ts
// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import TerrainSourceControls, { terrainStatusText } from './TerrainSourceControls.svelte';
import { terrainSource } from '$lib/sim/stores/terrainSource';
import { googleTilesStatus } from '$lib/sim/terrain/googleState';

afterEach(() => {
    terrainSource.setSource('open');
    terrainSource.setGoogleKey('');
    googleTilesStatus.set({ state: 'idle' });
    document.body.replaceChildren();
});

describe('terrain source controls', () => {
    it('the status line says what the Google layer does', () => {
        expect(terrainStatusText({ state: 'idle' }, '')).toBe('enter a Google Maps Platform API key');
        expect(terrainStatusText({ state: 'loading' }, 'k')).toBe('loading Google 3D tiles…');
        expect(terrainStatusText({ state: 'streaming' }, 'k')).toBe('Google 3D tiles');
        expect(terrainStatusText({ state: 'unlevelled' }, 'k')).toBe("Google 3D tiles — sea level not found, placed unlevelled");
        expect(terrainStatusText({ state: 'error', message: '403 Forbidden' }, 'k')).toBe('Google 3D failed: 403 Forbidden — showing the open data');
    });

    it('choose Google 3D, enter the key (masked, show / hide), saved', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(TerrainSourceControls, { target });
        flushSync();
        expect(target.querySelector('input')).toBeNull();
        [...target.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Google 3D')!.click();
        flushSync();
        const input = target.querySelector('input')!;
        expect(input.type).toBe('password');
        input.value = ' my-key ';
        input.dispatchEvent(new Event('change', { bubbles: true }));
        flushSync();
        expect(get(terrainSource)).toEqual({ source: 'google', googleKey: 'my-key' });
        target.querySelector<HTMLButtonElement>('button[aria-label="Show the key"]')!.click();
        flushSync();
        expect(target.querySelector('input')!.type).toBe('text');
        unmount(c);
    });
});
```

- [ ] **Step 2: Run it** — `npx vitest run src/lib/sim/components/hud/TerrainSourceControls.svelte.test.ts` — Expected: FAIL (component not found).

- [ ] **Step 3: Implement** (`TerrainSourceControls.svelte`):

```svelte
<!--
  TerrainSourceControls — under the Graphics panel's terrain chip: the terrain source (open data | Google 3D),
  and for Google 3D the API key (masked, saved in this browser only) and what the layer does.
-->
<script lang="ts" module>
    import type { GoogleTilesStatus } from '$lib/sim/terrain/googleState';

    export function terrainStatusText(status: GoogleTilesStatus, key: string): string {
        if (!key) return 'enter a Google Maps Platform API key';
        switch (status.state) {
            case 'loading': return 'loading Google 3D tiles…';
            case 'streaming': return 'Google 3D tiles';
            case 'unlevelled': return 'Google 3D tiles — sea level not found, placed unlevelled';
            case 'error': return `Google 3D failed: ${status.message} — showing the open data`;
            default: return 'loading Google 3D tiles…';
        }
    }
</script>

<script lang="ts">
    import { terrainSource, type TerrainSource } from '$lib/sim/stores/terrainSource';
    import { googleTilesStatus } from '$lib/sim/terrain/googleState';

    let showKey = $state(false);
    const SOURCES: { id: TerrainSource; label: string; title: string }[] = [
        { id: 'open', label: 'open data', title: 'AWS Terrarium elevation + aerial imagery (free)' },
        { id: 'google', label: 'Google 3D', title: "Google's Photorealistic 3D Tiles (your API key; quays, buildings, ships)" },
    ];
    function chip(on: boolean): string {
        return `rounded border px-2 py-0.5 ${on ? 'border-sky-400 bg-sky-50 text-sky-900' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`;
    }
    const field = 'min-w-0 flex-1 rounded border border-slate-300 bg-white px-1 py-0.5 font-mono text-slate-900';
</script>

<div class="space-y-1">
    <div class="flex gap-1">
        {#each SOURCES as s (s.id)}
            <button type="button" class={chip($terrainSource.source === s.id)} title={s.title} onclick={() => terrainSource.setSource(s.id)}>{s.label}</button>
        {/each}
    </div>
    {#if $terrainSource.source === 'google'}
        <div class="flex gap-1">
            <input class={field} type={showKey ? 'text' : 'password'} autocomplete="off" spellcheck="false"
                placeholder="Google Maps Platform API key" value={$terrainSource.googleKey}
                onchange={(e) => terrainSource.setGoogleKey((e.currentTarget as HTMLInputElement).value)} />
            <button type="button" class={chip(showKey)} aria-label={showKey ? 'Hide the key' : 'Show the key'}
                onclick={() => (showKey = !showKey)}>{showKey ? 'hide' : 'show'}</button>
        </div>
        <div class="text-[11px] text-slate-600">{terrainStatusText($googleTilesStatus, $terrainSource.googleKey)}</div>
    {/if}
</div>
```

  In `GraphicsPanel.svelte`: import it (`import TerrainSourceControls from './TerrainSourceControls.svelte';`), and right after the `<div class="flex gap-1">…terrain</button></div>` block add:

```svelte
            {#if $environment.terrain && atmo}
                <TerrainSourceControls />
            {/if}
```

  and extend the header comment's Scene line: "…location, terrain (source: open data | Google 3D with its key)".

- [ ] **Step 4: Run it** — same command — Expected: PASS; autofixer on both components; `npx vitest run src/lib/sim/components/hud` — Expected: PASS (the light-panels test checks the panel's classes: if it flags the new text colours, use the palette it expects).

- [ ] **Step 5: Commit** — `git add src/lib/sim/components/hud/TerrainSourceControls.svelte src/lib/sim/components/hud/TerrainSourceControls.svelte.test.ts src/lib/sim/components/hud/GraphicsPanel.svelte`, commit "graphics: the terrain source (open data | Google 3D), the key (masked, per browser) and the layer's status".

---

### Task 9: Live check with the user's key

**Files:** none (tuning constants in `googleTilesLayer.ts` only if the check calls for it).

- [ ] **Step 1: Full suite** — `npx vitest run` — Expected: all pass. `npx svelte-check --threshold error` — Expected: only the 7 pre-existing errors.
- [ ] **Step 2: Dev server** — in the worktree, `npx vite dev --port 5175 --strictPort --force` (background). Ask the user to open http://localhost:5175 (or the headful test window) and paste their key in Graphics → Scene → terrain → Google 3D. Never ask for the key in chat.
- [ ] **Step 3: Check at Valencia harbour** (location preset "valencia harbour", Atmosphere sky, terrain on, the sim running): the status reaches "Google 3D tiles"; quays, cranes and moored ships stand above our waves; no photographed sea shows through; the attribution (logo + credits) is bottom-right; a quay reads ≈ 2–3 m above the water (the levelling); the sun lights the tiles as the boat (change the sun elevation: they follow); frame times stay usable (note FPS before / after; raise `errorTarget` above 20 if it drags).
- [ ] **Step 4: Fallbacks** — enter a wrong key: the status says the error and the open data shows; fix the key: Google comes back. Switch to open data and back; switch the sky to Classic and back (no errors in the console).
- [ ] **Step 5: Commit any tuning** with a one-line message naming the constant and the measured reason; report results, including any double-shading or softness seen up close.
