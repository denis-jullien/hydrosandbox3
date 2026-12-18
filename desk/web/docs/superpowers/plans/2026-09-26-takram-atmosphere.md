# Adopt takram three-atmosphere Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** takram's WebGPU atmosphere (sky, AtmosphereLight, sky environment, aerial perspective) as the default sky, anchored at a configurable location, with manual or real-time sun (moon + stars), a far water ring to the horizon, and today's sky + clouds kept as "Classic" (selectable and automatic fallback).

**Architecture:** Pure, tested modules: `atmosphere/frame.ts` (world↔ECEF), `stores/location.ts`, `sunSource.ts` (manual / real-time via astronomy-engine), `skyMode.ts` (`effectiveSky`), `atmosphere/exposure.ts`. All takram code lives in `atmosphere/runtime.ts`, loaded by a dynamic import before the canvas mounts (failure ⇒ Classic). `Scene.svelte` becomes a switch between `ClassicSky.svelte` (today's code) and `AtmosphereSky.svelte`; `RenderPipeline` adds `aerialPerspective` in Atmosphere mode.

**Tech Stack:** @takram/three-atmosphere 0.19.1 (`/webgpu`), @takram/three-geospatial 0.9.1, astronomy-engine, patch-package, three 0.186.1 (WebGPU/TSL), Threlte 8, Svelte 5, vitest.

**Spec:** `docs/superpowers/specs/2026-09-26-takram-atmosphere-design.md`

## Global Constraints

- Branch `beauty`, in `/home/denis/chGit/fcs-webgui`. Before every commit: `git branch --show-current` must print `beauty` (another session switches branches in this directory; if it is not `beauty`, STOP and tell the user — never commit elsewhere).
- Stage only files this plan touches (the user's `.gitignore` / `.mcp.json` / `.claude/` / `.ignore` changes are theirs).
- Water displacement untouched (surface-exactness).
- takram packages pinned exactly (0.19.1 / 0.9.1), #111 patched via `patch-package` (`postinstall`), `.npmrc` `legacy-peer-deps=true`.
- World axes (x = E, y = U, z = −N); water plane y = 0 is the location altitude; azimuth from north, clockwise.
- Location presets: lake-geneva (46.45, 6.60, 372), mediterranean (43.10, 5.90, 0), north-sea (54.00, 7.00, 0); clamps lat ±90, lon wrapped to [−180, 180), alt −100…5000.
- Environment additions: `sky: 'atmosphere' | 'classic'` (default atmosphere), `sunMode: 'manual' | 'realtime'` (default manual), `realtimeOverride: string | null` (ISO; null = now).
- Real-time update period 1 s; night (sun < −6°) exposure uses the −6° knot.
- Far water ring to ≥ 20 km; camera near 0.1, far 25000.
- svelte-autofixer on changed `.svelte`; `npm run check` 7 pre-existing errors only; `npx vitest run` green; `npm run build` ok.
- Visual checks: scratchpad `shoot.cjs` (HEADFUL=1, `--ignore-gpu-blocklist`, localhost; `QS=` for query, `BASE=` for preview). Sim: `cd ../fcs-sandbox2 && pixi run -e ros ros-view vessel:=minipoc` (if another sim already listens on :8865, use it read-only; do not stop processes you did not start). Dev: `npm run dev -- --port 5173`.
- Commit trailers:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb
  ```

## Review Focus

1. takram import fails (patch missing, bad upgrade) → viewer renders Classic with the card notice, no uncaught errors. Test (`effectiveSky`) in Task 4; simulated in Task 9.
2. Stored environment/location from earlier sub-projects or corrupt values → defaults/clamps, sun/exposure kept. Tests in Tasks 2 and 3.
3. Real-time at night / polar day / invalid override string → finite directions, exposure clamped, override ignored. Tests in Task 3.
4. Mode switch Atmosphere ↔ Classic at runtime → no leaked lights/background/environment nodes, no page errors, shadows keep working (castShadow never toggled). Verified in Task 9.
5. Far water ring + camera far 25 km → no depth artefacts at the hull/water line (foam, refraction). Verified in Task 6.

---

### Task 1: Dependency, #111 patches, smoke test

**Files:**
- Modify: `package.json`, `package-lock.json`
- Create: `.npmrc`, `patches/@takram+three-atmosphere+0.19.1.patch`, `patches/@takram+three-geospatial+0.9.1.patch`
- Create: `src/lib/sim/atmosphere/takram.smoke.test.ts`

- [ ] **Step 1: `.npmrc`** — content `legacy-peer-deps=true`.
- [ ] **Step 2: Install pinned** — `npm install --save-exact @takram/three-atmosphere@0.19.1 @takram/three-geospatial@0.9.1 astronomy-engine@$(node -p "require('./node_modules/astronomy-engine/package.json').version" 2>/dev/null || echo 2.1.19)` and `npm install --save-dev patch-package`; add `"postinstall": "patch-package"` to `scripts`.
- [ ] **Step 3: Write the failing smoke test**

```ts
// src/lib/sim/atmosphere/takram.smoke.test.ts
// Guards the patch-package fix for takram issue #111 (three r185+ removed struct().layout): the
// WebGPU entry must import and build its context under three 0.186.
import { describe, expect, it } from 'vitest';

describe('takram three-atmosphere WebGPU entry', () => {
    it('imports and constructs an AtmosphereContext', async () => {
        const m = await import('@takram/three-atmosphere/webgpu');
        const ctx = new m.AtmosphereContext();
        expect(ctx.matrixWorldToECEF.value.elements).toHaveLength(16);
        expect(typeof m.aerialPerspective).toBe('function');
        expect(typeof m.skyBackground).toBe('function');
    });
});
```

- [ ] **Step 4: Prove it fails unpatched** — `rm -rf node_modules/@takram && npm install --ignore-scripts` (reinstalls pristine packages without running postinstall), then `npx vitest run src/lib/sim/atmosphere/takram.smoke.test.ts` — Expected: FAIL ("Cannot read properties of undefined (reading 'name')").
- [ ] **Step 5: Create the patches** — apply the edits to the pristine builds:
  - `node_modules/@takram/three-atmosphere/build/webgpu.js`: replace every `(\w+)\.layout\.name` with `($1.layout?.name ?? $1.name)` (5 sites).
  - `node_modules/@takram/three-geospatial/build/webgpu.js`: insert before the line containing `if ("layout" in s && s.layout instanceof` the line
    `  if (typeof s == "function" && typeof s.name == "string" && s.isStruct !== void 0 || (typeof s=="function" && s.name)) return s.name;`
  - Then `npx patch-package @takram/three-atmosphere @takram/three-geospatial` (writes `patches/`).
- [ ] **Step 6: Prove patch-package applies** — `rm -rf node_modules/@takram && npm install` (runs postinstall) → smoke test PASS; full `npx vitest run` green; `npm run check` 7 pre-existing.
- [ ] **Step 7: Commit** (check branch = beauty)

```bash
git add .npmrc package.json package-lock.json patches src/lib/sim/atmosphere/takram.smoke.test.ts
git commit -m "deps: takram three-atmosphere 0.19.1 + three-geospatial 0.9.1 (pinned), #111 fix for three r185+ carried by patch-package, legacy-peer-deps (vanilla API, no React/R3F); smoke test guards the patch

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: World↔ECEF frame + location store

**Files:**
- Create: `src/lib/sim/atmosphere/frame.ts`, `src/lib/sim/atmosphere/frame.test.ts`
- Create: `src/lib/sim/stores/location.ts`, `src/lib/sim/stores/location.test.ts`

**Interfaces:**
- Produces: `worldToECEF(latDeg, lonDeg, altM): Matrix4`; `worldDirToECEF(m: Matrix4, dirWorld: Vector3, out?: Vector3): Vector3`; `ecefDirToWorld(m: Matrix4, dirECEF: Vector3, out?: Vector3): Vector3`; `LOCATION_PRESETS`; `type LocationPreset`; `interface LocationState { preset: LocationPreset | 'custom'; latitudeDeg; longitudeDeg; altitudeM }`; `DEFAULT_LOCATION`; `parseLocation(raw)`; `location` store (`subscribe`, `setPreset`, `setCustom(lat, lon, alt)`).

- [ ] **Step 1: Failing tests**

```ts
// src/lib/sim/atmosphere/frame.test.ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { ecefDirToWorld, worldDirToECEF, worldToECEF } from './frame';

const RAD = Math.PI / 180;
const close = (a: Vector3, b: Vector3) => expect(a.distanceTo(b)).toBeLessThan(1e-6);

describe('worldToECEF', () => {
    const lat = 46.45, lon = 6.6;
    const m = worldToECEF(lat, lon, 372);
    const east = new Vector3(-Math.sin(lon * RAD), Math.cos(lon * RAD), 0);
    const north = new Vector3(-Math.sin(lat * RAD) * Math.cos(lon * RAD), -Math.sin(lat * RAD) * Math.sin(lon * RAD), Math.cos(lat * RAD));
    const up = new Vector3(Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD));

    it('maps world x→east, y→up, z→south at the geodetic point', () => {
        close(worldDirToECEF(m, new Vector3(1, 0, 0)), east);
        close(worldDirToECEF(m, new Vector3(0, 1, 0)), up);
        close(worldDirToECEF(m, new Vector3(0, 0, -1)), north);
    });
    it('puts the world origin at the WGS84 point (within 1 m of the spherical estimate direction, radius ≈ 6.37e6 m)', () => {
        const o = new Vector3().setFromMatrixPosition(m);
        expect(o.length()).toBeGreaterThan(6.36e6);
        expect(o.length()).toBeLessThan(6.38e6);
        expect(o.clone().normalize().angleTo(up)).toBeLessThan(0.004);   // geodetic vs geocentric latitude
    });
    it('round-trips directions (orthonormal rotation)', () => {
        const d = new Vector3(0.3, 0.8, -0.52).normalize();
        close(ecefDirToWorld(m, worldDirToECEF(m, d)), d);
    });
});
```

```ts
// src/lib/sim/stores/location.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_LOCATION, LOCATION_PRESETS, parseLocation } from './location';

describe('parseLocation', () => {
    it('defaults to Lake Geneva on missing/corrupt storage', () => {
        expect(DEFAULT_LOCATION).toEqual({ preset: 'lake-geneva', ...LOCATION_PRESETS['lake-geneva'] });
        expect(parseLocation(null)).toEqual(DEFAULT_LOCATION);
        expect(parseLocation('{oops')).toEqual(DEFAULT_LOCATION);
        expect(parseLocation('{"latitudeDeg":"x"}')).toEqual(DEFAULT_LOCATION);
    });
    it('clamps latitude, wraps longitude, clamps altitude', () => {
        expect(parseLocation(JSON.stringify({ preset: 'custom', latitudeDeg: 95, longitudeDeg: 190, altitudeM: 9000 })))
            .toEqual({ preset: 'custom', latitudeDeg: 90, longitudeDeg: -170, altitudeM: 5000 });
    });
});
```

- [ ] **Step 2: Run** — Expected: FAIL (modules missing).

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/atmosphere/frame.ts
// Local scene ↔ ECEF. World axes (x = East, y = Up, z = −North) at a geodetic point (WGS84):
// worldToECEF = ENU→ECEF (takram Ellipsoid) × world→ENU.

import { Matrix3, Matrix4, Vector3 } from 'three';
import { Ellipsoid, Geodetic, radians } from '@takram/three-geospatial';

const WORLD_TO_ENU = new Matrix4().set(
    1, 0, 0, 0,     // e = x
    0, 0, -1, 0,    // n = −z
    0, 1, 0, 0,     // u = y
    0, 0, 0, 1,
);

export function worldToECEF(latDeg: number, lonDeg: number, altM: number): Matrix4 {
    const origin = new Geodetic(radians(lonDeg), radians(latDeg), altM).toECEF();
    const enuToECEF = Ellipsoid.WGS84.getEastNorthUpFrame(origin, new Matrix4());
    return new Matrix4().multiplyMatrices(enuToECEF, WORLD_TO_ENU);
}

const rot = new Matrix3();
export function worldDirToECEF(m: Matrix4, dirWorld: Vector3, out = new Vector3()): Vector3 {
    return out.copy(dirWorld).applyMatrix3(rot.setFromMatrix4(m)).normalize();
}
export function ecefDirToWorld(m: Matrix4, dirECEF: Vector3, out = new Vector3()): Vector3 {
    return out.copy(dirECEF).applyMatrix3(rot.setFromMatrix4(m).transpose()).normalize();
}
```

```ts
// src/lib/sim/stores/location.ts
// Where the local scene sits on Earth (drives takram's frame and the real-time sun). Persisted.

import { writable } from 'svelte/store';

export type LocationPreset = 'lake-geneva' | 'mediterranean' | 'north-sea';
export const LOCATION_PRESETS: Record<LocationPreset, { latitudeDeg: number; longitudeDeg: number; altitudeM: number }> = {
    'lake-geneva':   { latitudeDeg: 46.45, longitudeDeg: 6.60, altitudeM: 372 },
    'mediterranean': { latitudeDeg: 43.10, longitudeDeg: 5.90, altitudeM: 0 },
    'north-sea':     { latitudeDeg: 54.00, longitudeDeg: 7.00, altitudeM: 0 },
};

export interface LocationState {
    preset: LocationPreset | 'custom';
    latitudeDeg: number;
    longitudeDeg: number;
    altitudeM: number;
}

export const DEFAULT_LOCATION: LocationState = { preset: 'lake-geneva', ...LOCATION_PRESETS['lake-geneva'] };

const KEY = 'fcs-viewer-location';
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const wrapLon = (v: number) => ((((v + 180) % 360) + 360) % 360) - 180;
const isPreset = (p: unknown): p is LocationPreset => typeof p === 'string' && Object.hasOwn(LOCATION_PRESETS, p);

export function parseLocation(raw: string | null): LocationState {
    if (!raw) return DEFAULT_LOCATION;
    let v: Record<string, unknown>;
    try {
        v = JSON.parse(raw);
    } catch {
        return DEFAULT_LOCATION;
    }
    const { latitudeDeg: la, longitudeDeg: lo, altitudeM: al, preset } = v ?? {};
    if (![la, lo, al].every((x) => typeof x === 'number' && Number.isFinite(x))) return DEFAULT_LOCATION;
    return {
        preset: isPreset(preset) ? preset : 'custom',
        latitudeDeg: clamp(la as number, -90, 90),
        longitudeDeg: wrapLon(lo as number),
        altitudeM: clamp(al as number, -100, 5000),
    };
}

function load(): LocationState {
    try {
        return parseLocation(localStorage.getItem(KEY));
    } catch {
        return DEFAULT_LOCATION;
    }
}

function createLocation() {
    const store = writable<LocationState>(typeof localStorage === 'undefined' ? DEFAULT_LOCATION : load());
    store.subscribe((s) => {
        try {
            localStorage.setItem(KEY, JSON.stringify(s));
        } catch {
            /* session-only */
        }
    });
    return {
        subscribe: store.subscribe,
        setPreset(p: LocationPreset) {
            store.set({ preset: p, ...LOCATION_PRESETS[p] });
        },
        setCustom(lat: number, lon: number, alt: number) {
            store.set(parseLocation(JSON.stringify({ preset: 'custom', latitudeDeg: lat, longitudeDeg: lon, altitudeM: alt })));
        },
    };
}

export const location = createLocation();
```

- [ ] **Step 4: Run** — Expected: PASS. Full suite green.
- [ ] **Step 5: Commit** (branch = beauty)

```bash
git add src/lib/sim/atmosphere/frame.ts src/lib/sim/atmosphere/frame.test.ts src/lib/sim/stores/location.ts src/lib/sim/stores/location.test.ts
git commit -m "atmosphere: world(E,U,−N)↔ECEF frame at a WGS84 point and a persisted location store (presets, clamped custom)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Environment fields + sun source (manual / real time)

**Files:**
- Modify: `src/lib/sim/stores/environment.ts`, `src/lib/sim/stores/environment.test.ts`
- Create: `src/lib/sim/sunSource.ts`, `src/lib/sim/sunSource.test.ts`
- Create: `src/lib/sim/stores/effectiveSun.ts`

**Interfaces:**
- Produces:
  - `EnvironmentState` gains `sky: SkyMode`, `sunMode: SunMode`, `realtimeOverride: string | null`; `type SkyMode = 'atmosphere' | 'classic'`, `type SunMode = 'manual' | 'realtime'`; store methods `setSky(m)`, `setSunMode(m)`, `setRealtimeOverride(iso | null)`.
  - `interface SunState { elevationDeg; azimuthDeg; moon: { elevationDeg; azimuthDeg } | null; date: Date | null }`
  - `sunFromEnvironment(env: EnvironmentState, loc: LocationState, now: Date): SunState`
  - `effectiveSun: Readable<SunState>` (re-derived every 1 s in real-time mode).

- [ ] **Step 1: Failing tests**

```ts
// src/lib/sim/sunSource.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_ENVIRONMENT } from './stores/environment';
import { DEFAULT_LOCATION } from './stores/location';
import { sunFromEnvironment } from './sunSource';

const env = (over: object) => ({ ...DEFAULT_ENVIRONMENT, ...over });

describe('sunFromEnvironment', () => {
    it('manual mode returns the slider sun and no moon', () => {
        const s = sunFromEnvironment(env({ sunMode: 'manual', sunElevationDeg: 12, sunAzimuthDeg: 200 }), DEFAULT_LOCATION, new Date());
        expect(s).toEqual({ elevationDeg: 12, azimuthDeg: 200, moon: null, date: null });
    });
    it('real time: solar noon at Lake Geneva on the June solstice is ≈ 67° high, due south', () => {
        const s = sunFromEnvironment(env({ sunMode: 'realtime', realtimeOverride: '2026-06-21T11:35:00Z' }), DEFAULT_LOCATION, new Date());
        expect(s.elevationDeg).toBeGreaterThan(66.5);
        expect(s.elevationDeg).toBeLessThan(67.5);
        expect(s.azimuthDeg).toBeGreaterThan(170);
        expect(s.azimuthDeg).toBeLessThan(190);
        expect(s.moon).not.toBeNull();
    });
    it('real time at night gives a finite negative sun; an invalid override falls back to now', () => {
        const night = sunFromEnvironment(env({ sunMode: 'realtime', realtimeOverride: '2026-12-21T23:00:00Z' }), DEFAULT_LOCATION, new Date());
        expect(night.elevationDeg).toBeLessThan(-30);
        const now = new Date('2026-03-20T12:00:00Z');
        const bad = sunFromEnvironment(env({ sunMode: 'realtime', realtimeOverride: 'not a date' }), DEFAULT_LOCATION, now);
        expect(bad.date?.toISOString()).toBe(now.toISOString());
    });
});
```

Append to `environment.test.ts`:

```ts
describe('parseEnvironment sky / sun mode fields', () => {
    const base = { preset: 'noon', sunElevationDeg: 60, sunAzimuthDeg: 180, exposure: 1 };
    it('defaults the new fields for older stored objects', () => {
        expect(parseEnvironment(JSON.stringify(base))).toMatchObject({ sky: 'atmosphere', sunMode: 'manual', realtimeOverride: null });
    });
    it('validates them', () => {
        expect(parseEnvironment(JSON.stringify({ ...base, sky: 'classic', sunMode: 'realtime', realtimeOverride: '2026-06-21T12:00' })))
            .toMatchObject({ sky: 'classic', sunMode: 'realtime', realtimeOverride: '2026-06-21T12:00' });
        expect(parseEnvironment(JSON.stringify({ ...base, sky: 'space', sunMode: 1, realtimeOverride: 'x' })))
            .toMatchObject({ sky: 'atmosphere', sunMode: 'manual', realtimeOverride: null });
    });
});
```

(Also update the two existing whole-object `toEqual` expectations in `environment.test.ts` to include `sky: 'atmosphere', sunMode: 'manual', realtimeOverride: null`.)

- [ ] **Step 2: Run** — Expected: FAIL.

- [ ] **Step 3: Implement**
  - `environment.ts`: add types, defaults (`sky: 'atmosphere'`, `sunMode: 'manual'`, `realtimeOverride: null`), parsing (`sky ∈ {atmosphere, classic}`, `sunMode ∈ {manual, realtime}`, `realtimeOverride` kept only if `typeof === 'string' && !Number.isNaN(Date.parse(v))`), and the three setters.
  - `sunSource.ts`:

```ts
// src/lib/sim/sunSource.ts
// Effective sun (and moon) for the scene: the manual sliders, or the real sun/moon at the
// location for the chosen instant (astronomy-engine; azimuth from north, clockwise).

import { Body, Equator, Horizon, Observer } from 'astronomy-engine';
import type { EnvironmentState } from './stores/environment';
import type { LocationState } from './stores/location';

export interface SunState {
    elevationDeg: number;
    azimuthDeg: number;
    moon: { elevationDeg: number; azimuthDeg: number } | null;
    date: Date | null;
}

function horizontal(body: Body, date: Date, observer: Observer) {
    const eq = Equator(body, date, observer, true, true);
    const h = Horizon(date, observer, eq.ra, eq.dec, 'normal');
    return { elevationDeg: h.altitude, azimuthDeg: h.azimuth };
}

export function sunFromEnvironment(env: EnvironmentState, loc: LocationState, now: Date): SunState {
    if (env.sunMode !== 'realtime') {
        return { elevationDeg: env.sunElevationDeg, azimuthDeg: env.sunAzimuthDeg, moon: null, date: null };
    }
    const parsed = env.realtimeOverride ? new Date(env.realtimeOverride) : null;
    const date = parsed && !Number.isNaN(parsed.getTime()) ? parsed : now;
    const observer = new Observer(loc.latitudeDeg, loc.longitudeDeg, loc.altitudeM);
    const sun = horizontal(Body.Sun, date, observer);
    return { ...sun, moon: horizontal(Body.Moon, date, observer), date };
}
```

  - `stores/effectiveSun.ts`:

```ts
// Effective sun state: re-derived from environment + location, and every second in real time.
import { derived, readable } from 'svelte/store';
import { environment } from './environment';
import { location } from './location';
import { sunFromEnvironment } from '$lib/sim/sunSource';

const clock = readable(new Date(), (set) => {
    const id = setInterval(() => set(new Date()), 1000);
    return () => clearInterval(id);
});

export const effectiveSun = derived([environment, location, clock], ([env, loc, now]) => sunFromEnvironment(env, loc, now));
```

- [ ] **Step 4: Run** — Expected: PASS. Full suite green.
- [ ] **Step 5: Commit** (branch = beauty)

```bash
git add src/lib/sim/stores/environment.ts src/lib/sim/stores/environment.test.ts src/lib/sim/sunSource.ts src/lib/sim/sunSource.test.ts src/lib/sim/stores/effectiveSun.ts
git commit -m "viewer: sky mode + sun mode in the environment store; effective sun from the sliders or the real sun/moon at the location (astronomy-engine, 1 s clock, override instant)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Atmosphere runtime (dynamic) + sky mode decision

**Files:**
- Create: `src/lib/sim/atmosphere/runtime.ts`
- Create: `src/lib/sim/skyMode.ts`, `src/lib/sim/skyMode.test.ts`
- Modify: `src/routes/viewer/+page.svelte` (load runtime before the canvas; install into the renderer)

**Interfaces:**
- Produces:
  - `effectiveSky(requested: SkyMode, runtimeOk: boolean): SkyMode`
  - `interface AtmosphereRuntime { install(r: WebGPURenderer): void; setFrame(m: Matrix4): void; setCamera(c: Camera): void; setSun(dirECEF: Vector3): void; setMoon(dirECEF: Vector3 | null): void; setStars(date: Date | null): void; skyBackground(): unknown; skyEnvironment(): unknown; aerialPerspective(color: unknown, depth: unknown): unknown; createLight(distance: number): DirectionalLight & { indirect: { value: boolean } } }`
  - `loadAtmosphere(): Promise<AtmosphereRuntime | null>` (null on failure, error logged).

- [ ] **Step 1: Failing test**

```ts
// src/lib/sim/skyMode.test.ts
import { describe, expect, it } from 'vitest';
import { effectiveSky } from './skyMode';

describe('effectiveSky', () => {
    it('uses the atmosphere only when requested and loaded; otherwise Classic', () => {
        expect(effectiveSky('atmosphere', true)).toBe('atmosphere');
        expect(effectiveSky('atmosphere', false)).toBe('classic');
        expect(effectiveSky('classic', true)).toBe('classic');
        expect(effectiveSky('classic', false)).toBe('classic');
    });
});
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** `skyMode.ts`:

```ts
import type { SkyMode } from './stores/environment';
/** Atmosphere needs its runtime (takram WebGPU entry) to have loaded; otherwise Classic. */
export function effectiveSky(requested: SkyMode, runtimeOk: boolean): SkyMode {
    return requested === 'atmosphere' && runtimeOk ? 'atmosphere' : 'classic';
}
```

and `atmosphere/runtime.ts`:

```ts
// The only module that touches takram. Loaded by a dynamic import so a broken takram build (e.g.
// the #111 patch missing after an upgrade) can only ever push the viewer to Classic.

import type { Camera, DirectionalLight, Matrix4, Vector3 } from 'three';
import type { WebGPURenderer } from 'three/webgpu';

export interface AtmosphereRuntime {
    install(r: WebGPURenderer): void;
    setFrame(m: Matrix4): void;
    setCamera(c: Camera): void;
    setSun(dirECEF: Vector3): void;
    setMoon(dirECEF: Vector3 | null): void;
    setStars(date: Date | null): void;
    skyBackground(): unknown;
    skyEnvironment(): unknown;
    aerialPerspective(color: unknown, depth: unknown): unknown;
    createLight(distance: number): DirectionalLight & { indirect: { value: boolean } };
}

export async function loadAtmosphere(): Promise<AtmosphereRuntime | null> {
    try {
        const [w, a, { context }] = await Promise.all([
            import('@takram/three-atmosphere/webgpu'),
            import('@takram/three-atmosphere'),
            import('three/tsl'),
        ]);
        const ctx = new w.AtmosphereContext();
        const below = { set: (v: Vector3) => v.set(0, 0, -1) };
        return {
            install(r) {
                // Casts: takram's typings target three 0.184.
                r.contextNode = context({ ...(r.contextNode.value as object), getAtmosphere: () => ctx });
                r.library.addLight(w.AtmosphereLightNode as never, w.AtmosphereLight);
            },
            setFrame: (m) => void ctx.matrixWorldToECEF.value.copy(m),
            setCamera: (c) => void (ctx.camera = c),
            setSun: (d) => void ctx.sunDirectionECEF.value.copy(d),
            setMoon: (d) => void (d ? ctx.moonDirectionECEF.value.copy(d) : below.set(ctx.moonDirectionECEF.value)),
            setStars: (date) => void (date && a.getECIToECEFRotationMatrix(date, ctx.matrixECIToECEF.value)),
            skyBackground: () => w.skyBackground(),
            skyEnvironment: () => w.skyEnvironment(),
            aerialPerspective: (color, depth) => w.aerialPerspective(color as never, depth as never),
            createLight: (distance) => new w.AtmosphereLight(distance) as never,
        };
    } catch (e) {
        console.error('[atmosphere] takram WebGPU runtime unavailable — using Classic sky', e);
        return null;
    }
}
```

(The moon "off" direction points at the ECEF south pole, i.e. below the horizon for northern sites; refine in Task 5 by using the local down vector through the frame if needed.)

- [ ] **Step 4: Page wiring** — in `+page.svelte`: `import { loadAtmosphere, type AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';`; `let atmosphere = $state<AtmosphereRuntime | null | undefined>(undefined);`; in the existing WebGPU-check `onMount`, run both: `Promise.all([checkWebGpu(...), loadAtmosphere()]).then(([r, atm]) => { atmosphere = atm; gpu = r.ok ? 'ok' : r.reason; })`; render the canvas only when `gpu === 'ok'` (atmosphere is resolved by then); in `createRenderer` after construction: `atmosphere?.install(r);`; pass `{atmosphere}` to `<Scene … {atmosphere} />` and `<RenderPipeline {atmosphere} />` (props added in Task 5).
- [ ] **Step 5: Verify + commit** — vitest green, check, autofixer on the page.

```bash
git add src/lib/sim/atmosphere/runtime.ts src/lib/sim/skyMode.ts src/lib/sim/skyMode.test.ts src/routes/viewer/+page.svelte
git commit -m "atmosphere: takram runtime behind a dynamic import (failure ⇒ Classic), installed into the renderer before first compile; effectiveSky decision

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: ClassicSky / AtmosphereSky split + pipeline aerial perspective

**Files:**
- Create: `src/lib/sim/components/ClassicSky.svelte` (today's Scene body minus `<Water>`)
- Create: `src/lib/sim/components/AtmosphereSky.svelte`
- Modify: `src/lib/sim/components/Scene.svelte` (switch), `src/lib/sim/components/RenderPipeline.svelte`
- Create: `src/lib/sim/atmosphere/exposure.ts` (initial flat curve; measured in Task 8)

**Interfaces:**
- Consumes: runtime (Task 4), `effectiveSun` (Task 3), `worldToECEF` / `worldDirToECEF` (Task 2), `location` store, `effectiveSky`.
- Produces: `atmosphereExposure(elevDeg: number): number` (initially `2` everywhere, with the knot-table shape of `sunExposure`).

- [ ] **Step 1: `ClassicSky.svelte`** — move the current `Scene.svelte` script + markup (CloudSky, DirectionalLight, bake scheduler, cloud uniforms, wind) into `ClassicSky.svelte` unchanged except: take sun elevation/azimuth from `$effectiveSun` instead of `$environment.sunElevationDeg/Azimuth` (so real-time works in Classic too); no `<Water>`.
- [ ] **Step 2: `AtmosphereSky.svelte`**

```svelte
<!--
  AtmosphereSky — takram atmosphere: sky background + sky environment (reflections / sky light),
  AtmosphereLight (sun, shadows as before, castShadow never toggled), frame from the location,
  sun/moon/stars from the effective sun. Our cloud shadows are off (no cumulus in this mode).
-->
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { onDestroy } from 'svelte';
    import { Object3D, Vector3, type Group } from 'three';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';
    import { worldDirToECEF, worldToECEF } from '$lib/sim/atmosphere/frame';
    import { location } from '$lib/sim/stores/location';
    import { effectiveSun } from '$lib/sim/stores/effectiveSun';
    import { qualitySettings } from '$lib/sim/stores/renderQuality';
    import { applyShadowMapSize } from '$lib/sim/skyControl';
    import { cloudUniforms } from '$lib/sim/clouds/field';
    import { sunDirection } from '$lib/sim/sun';

    let { atmosphere, target }: { atmosphere: AtmosphereRuntime; target?: Group } = $props();
    const { scene, camera } = useThrelte();

    const light = atmosphere.createLight(100);
    light.castShadow = true;
    light.indirect.value = false;                       // sky light comes from skyEnvironment
    light.shadow.bias = -0.0003;
    light.shadow.normalBias = 0.05;
    Object.assign(light.shadow.camera, { near: 30, far: 200, left: -30, right: 30, top: 30, bottom: -30 });
    light.shadow.camera.updateProjectionMatrix();
    const lightTarget = new Object3D();
    light.target = lightTarget;
    scene.add(light, lightTarget);
    scene.backgroundNode = atmosphere.skyBackground() as never;
    scene.environmentNode = atmosphere.skyEnvironment() as never;
    cloudUniforms.cumulus.value = 0;
    cloudUniforms.cirrus.value = 0;

    const frame = $derived(worldToECEF($location.latitudeDeg, $location.longitudeDeg, $location.altitudeM));
    const sunECEF = new Vector3();
    const moonECEF = new Vector3();
    $effect(() => {
        const m = frame;
        atmosphere.setFrame(m);
        const s = $effectiveSun;
        atmosphere.setSun(worldDirToECEF(m, new Vector3(...sunDirection(s.elevationDeg, s.azimuthDeg)), sunECEF));
        atmosphere.setMoon(s.moon ? worldDirToECEF(m, new Vector3(...sunDirection(s.moon.elevationDeg, s.moon.azimuthDeg)), moonECEF) : null);
        atmosphere.setStars(s.date);
    });
    $effect(() => void applyShadowMapSize(light.shadow, $qualitySettings.shadowMapSize));

    useTask(() => {
        const cam = camera.current;
        if (cam) atmosphere.setCamera(cam);
        if (target) lightTarget.position.copy(target.position);
    });

    onDestroy(() => {
        scene.remove(light, lightTarget);
        light.dispose();
        scene.backgroundNode = null;
        scene.environmentNode = null;
    });
</script>
```

(If `setMoon(null)`'s south-pole direction is above the horizon at southern locations, pass the local down vector instead: `worldDirToECEF(m, new Vector3(0, -1, 0))`.)

- [ ] **Step 3: `Scene.svelte`** becomes:

```svelte
<script lang="ts">
    import type { Group } from 'three';
    import Water from './Water.svelte';
    import ClassicSky from './ClassicSky.svelte';
    import AtmosphereSky from './AtmosphereSky.svelte';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';
    import { environment } from '$lib/sim/stores/environment';
    import { effectiveSky } from '$lib/sim/skyMode';

    let { target, atmosphere }: { target?: Group; atmosphere: AtmosphereRuntime | null } = $props();
    const sky = $derived(effectiveSky($environment.sky, atmosphere !== null));
</script>

{#if sky === 'atmosphere' && atmosphere}
    <AtmosphereSky {atmosphere} {target} />
{:else}
    <ClassicSky {target} />
{/if}
<Water {target} />
```

- [ ] **Step 4: `RenderPipeline.svelte`** — prop `atmosphere: AtmosphereRuntime | null`; `const sky = $derived(effectiveSky($environment.sky, atmosphere !== null))`; include `sky` in `builtFor` (rebuild when it changes); in `rebuild`:

```ts
        const scenePass = pass(scene, cam, { samples: 0 });
        const color = sky === 'atmosphere' && atmosphere
            ? atmosphere.aerialPerspective(scenePass.getTextureNode('output'), scenePass.getTextureNode('depth'))
            : scenePass;
        const output = renderOutput(color as never);
```

  and exposure: `gpu.toneMappingExposure = $environment.exposure * (sky === 'atmosphere' ? atmosphereExposure($effectiveSun.elevationDeg) : sunExposure($effectiveSun.elevationDeg));`
- [ ] **Step 5: `atmosphere/exposure.ts`** (flat for now):

```ts
// Exposure for takram's physical sky radiance by sun elevation (measured in Task 8).
export const ATMOSPHERE_EXPOSURE_KNOTS: readonly (readonly [number, number])[] = [[-6, 2], [90, 2]];
export function atmosphereExposure(elevDeg: number): number {
    const k = ATMOSPHERE_EXPOSURE_KNOTS;
    if (elevDeg <= k[0][0]) return k[0][1];
    if (elevDeg >= k[k.length - 1][0]) return k[k.length - 1][1];
    let i = 1;
    while (k[i][0] < elevDeg) i++;
    const [e0, x0] = k[i - 1];
    const [e1, x1] = k[i];
    const t = (elevDeg - e0) / (e1 - e0);
    return Math.exp(Math.log(x0) + t * (Math.log(x1) - Math.log(x0)));
}
```

- [ ] **Step 6: Verify** — autofixer on the four `.svelte` files; check; vitest; screenshots `?`(atmosphere default) vs sky=classic at noon/golden/sunset: both render, no page errors; switching via the store (temporary: set `localStorage` `fcs-viewer-environment` sky and reload) works.
- [ ] **Step 7: Commit** (branch = beauty)

```bash
git add src/lib/sim/components/ClassicSky.svelte src/lib/sim/components/AtmosphereSky.svelte src/lib/sim/components/Scene.svelte src/lib/sim/components/RenderPipeline.svelte src/lib/sim/atmosphere/exposure.ts
git commit -m "viewer: Scene switches ClassicSky (today's sky + clouds) and AtmosphereSky (takram sky, sky environment, AtmosphereLight, frame + sun/moon/stars from the effective sun); RenderPipeline adds aerial perspective in Atmosphere mode

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Far water ring + camera far

**Files:**
- Modify: `src/lib/sim/components/Water.svelte` (TILE_GRID), `src/lib/sim/components/CameraRig.svelte` (near/far)

- [ ] **Step 1: Rings** — after the existing 17 tiles, append flat rings at scales 9, 27, 81, 243 (8 tiles each: (±s, 0), (0, ±s), (±s, ±s), `sub: 0`, `scale: s`), generated in code:

```ts
    const FAR_RINGS = [9, 27, 81, 243];   // flat; reach ≈ (243 + 121.5) × 10.05 × 6 ≈ 22 km
    const TILE_GRID = [
        …existing 17 entries…,
        ...FAR_RINGS.flatMap((s) => [[-1, -1], [-1, 0], [-1, 1], [0, 1], [1, 1], [1, 0], [1, -1], [0, -1]]
            .map(([x, z]) => ({ x: x * s, z: z * s, sub: 0, scale: s }))),
    ];
```

  Update the comment block (footprint now ~22 km).
- [ ] **Step 2: Camera** — `CameraRig.svelte`: `near={0.1} far={25000}`.
- [ ] **Step 3: Verify** — Atmosphere at noon and sunset, horizon view: no dark band at the horizon; close-up of the hull at the waterline: foam edge and refraction as before (no z-fighting, no foam ring shift); Classic horizon unchanged or better; frame time unchanged within noise. If the foam edge degrades (16-bit refraction depth over 25 km), switch the refraction depth texture to `UnsignedIntType` and re-check; record the ruling.
- [ ] **Step 4: Commit** (branch = beauty)

```bash
git add src/lib/sim/components/Water.svelte src/lib/sim/components/CameraRig.svelte
git commit -m "water: flat far rings to ~22 km so the sea reaches the horizon (no virtual-ground band under the takram sky); camera near 0.1 / far 25 km

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: Environment card: sky, sun mode, location

**Files:**
- Modify: `src/lib/components/EnvironmentCard.svelte`

**Interfaces:**
- Consumes: `environment.setSky/setSunMode/setRealtimeOverride`, `location.setPreset/setCustom`, `LOCATION_PRESETS`, `effectiveSun` (to show the real sun elevation in real time), `atmosphereStatus` (derived in the page: pass `atmosphereAvailable` via a small writable in `atmosphere/runtime.ts`: `export const atmosphereAvailable = writable<boolean | null>(null)` set by `loadAtmosphere`).

- [ ] **Step 1: Controls** (Svelte, same chip style):
  - Sky: chips `atmosphere` / `classic`; if `$atmosphereAvailable === false`, show "Atmosphere unavailable — using Classic" in amber and disable the atmosphere chip.
  - Sun: chips `manual` / `real time`; in real time: `<input type="datetime-local">` bound to `realtimeOverride` (empty = now; `onchange` → `setRealtimeOverride(value || null)`), a line "sun {el}° · az {az}°" from `$effectiveSun`, and the sun presets + elevation/azimuth sliders disabled.
  - Location: chips for the three presets + `custom`; for custom: three number inputs (lat, lon, alt) calling `location.setCustom` on change.
  - Clouds: when the effective sky is atmosphere, the cloud chips and coverage slider get `disabled` and a muted note "clouds: coming with the takram clouds port".
- [ ] **Step 2: Verify** — autofixer; check; browser: every control changes the scene (location change moves the real-time sun; override datetime at night shows the night sky; switching sky modes live works).
- [ ] **Step 3: Commit** (branch = beauty)

```bash
git add src/lib/components/EnvironmentCard.svelte src/lib/sim/atmosphere/runtime.ts
git commit -m "sidebar: Environment card — sky Atmosphere/Classic (with unavailable notice), sun manual/real time (date-time override), location presets + custom; cloud controls disabled under the takram sky

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: Measured atmosphere exposure curve

**Files:**
- Modify: `src/lib/sim/atmosphere/exposure.ts`
- Create: `src/lib/sim/atmosphere/exposure.test.ts`

- [ ] **Step 1: Measure** — sweep (as in sub-project 1 Task 9): Atmosphere mode, manual sun, elevations −6, 0, 2, 6, 12, 20, 35, 60, 90 × exposure multipliers; default camera view; record mean scene luma (canvas region minus HUD). Derive per-elevation exposure for target luma 110 by day → 80 at 6°, 55 at 2°, 35 at 0°, 25 at −6°.
- [ ] **Step 2: Failing test** (with the measured knots written into the test's expectations only as properties):

```ts
// src/lib/sim/atmosphere/exposure.test.ts
import { describe, expect, it } from 'vitest';
import { ATMOSPHERE_EXPOSURE_KNOTS, atmosphereExposure } from './exposure';

describe('atmosphereExposure', () => {
    it('has measured knots from −6° to 90° and hits them', () => {
        expect(ATMOSPHERE_EXPOSURE_KNOTS.length).toBeGreaterThanOrEqual(6);
        expect(ATMOSPHERE_EXPOSURE_KNOTS[0][0]).toBe(-6);
        expect(ATMOSPHERE_EXPOSURE_KNOTS.at(-1)![0]).toBe(90);
        for (const [e, x] of ATMOSPHERE_EXPOSURE_KNOTS) expect(atmosphereExposure(e)).toBeCloseTo(x, 6);
    });
    it('decreases as the sun rises and clamps outside the table (night uses −6°)', () => {
        const xs = [-6, -1, 1, 4, 10, 25, 50, 90].map(atmosphereExposure);
        for (let i = 1; i < xs.length; i++) expect(xs[i]).toBeLessThan(xs[i - 1]);
        expect(atmosphereExposure(-40)).toBe(atmosphereExposure(-6));
    });
});
```

- [ ] **Step 3: Run** — FAIL (flat placeholder). **Step 4:** write the measured knots into `ATMOSPHERE_EXPOSURE_KNOTS`; PASS.
- [ ] **Step 5: Commit** (branch = beauty)

```bash
git add src/lib/sim/atmosphere/exposure.ts src/lib/sim/atmosphere/exposure.test.ts
git commit -m "atmosphere: exposure curve measured against takram's physical sky (−6°…90°, log-linear), night clamps at −6°

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: Acceptance, fallback, performance, README

**Files:**
- Modify: `README.md`

- [ ] **Step 1: A/B screenshots** — Atmosphere vs Classic at noon, golden, sunset (horizon view); real-time night with the moon up (pick an override date/time when the moon is > 20° at Lake Geneva, e.g. from `sunFromEnvironment(...).moon`) showing moon + stars; no horizon band.
- [ ] **Step 2: Mode switching** — switch Atmosphere → Classic → Atmosphere three times via the card; `pageerror` count 0; shadows present on the deck after each switch (sun 20°).
- [ ] **Step 3: Forced fallback** — temporarily make `loadAtmosphere` throw (edit, reload): Classic renders, the card shows the notice, console has the one `[atmosphere]` error, no uncaught errors; revert.
- [ ] **Step 4: Performance** — rAF average per quality in both modes; record.
- [ ] **Step 5: README** — Environment card sentence: add "sky (Atmosphere = takram physically based atmosphere, Classic = previous sky with our clouds; Classic is used automatically if the atmosphere cannot load), sun (manual or real time at the chosen location, with moon and stars), location".
- [ ] **Step 6: Final checks + commit** — vitest, check, build.

```bash
git add README.md
git commit -m "README: takram atmosphere, sky/sun/location controls

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
