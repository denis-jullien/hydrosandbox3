# Viewer render upgrade: adopt takram three-atmosphere (WebGPU)

2026-09-26. Approved in brainstorming, after a spike (branch `spike/takram-atmosphere`, commit
1dfd84b) showed `@takram/three-atmosphere/webgpu` rendering on three 0.186.1 once issue #111
(`struct().layout` removed in three r185+) is patched. Follows sub-projects 1 (foundation) and 2
(our clouds); the next sub-project ports `@takram/three-clouds` to TSL on top of this atmosphere.
Branch: `beauty`.

## Intent

The sky, sun/sky lighting and aerial perspective come from takram's physically based atmosphere
(Bruneton precomputed scattering + Hillaire multiple scattering, computed on the GPU), anchored at
a configurable place on Earth, with the sun either manual (today's controls) or real-time (with
moon and stars). Today's sky + clouds stay selectable as "Classic" and are the automatic fallback.
Surface-exactness is unaffected.

## Decisions (user)

| Topic | Decision |
| --- | --- |
| Adopt | takram three-atmosphere WebGPU path, patched for #111 |
| Workspace | this directory, branch `beauty` |
| Sun | manual (default) + "real time at location" toggle with optional date/time override |
| Location | configurable in the UI (presets + custom lat/lon/alt) |
| Clouds meanwhile | "Sky: Atmosphere \| Classic" switch; Atmosphere is clear until the clouds port; Classic = today's sky + clouds, also the fallback |

## 1. Dependency

- `@takram/three-atmosphere@0.19.1`, `@takram/three-geospatial@0.9.1`, pinned exactly.
- `patch-package` (dev dependency) with `postinstall: patch-package`; `patches/` holds:
  - `@takram+three-atmosphere+0.19.1.patch`: in `build/webgpu.js`, every `X.layout.name` →
    `(X.layout?.name ?? X.name)` (5 sites).
    Also (added later) in `build/shared2.js`: takram's `requestIdleCallback` gets `{ timeout: 100 }`
    — its LUTs are generated in idle slices, which starved while the page rendered continuously
    (the sky stayed black).
  - `@takram+three-geospatial+0.9.1.patch`: in `build/webgpu.js`, before the
    `"layout" in s && s.layout instanceof …` check, return `s.name` for struct functions.
- `.npmrc`: `legacy-peer-deps=true` (takram core lists `react` / `@react-three/fiber` as
  non-optional peers; we use the vanilla API only).
- A vitest smoke test imports `@takram/three-atmosphere/webgpu` and constructs an
  `AtmosphereContext` (fails if the patch is missing or broken after an upgrade).

## 2. Sky mode

- Environment store: `sky: 'atmosphere' | 'classic'`, default `'atmosphere'`; parse/clamp like the
  other fields (unknown → default; sub-project-1/2 stored objects keep their values).
- Environment card: "Sky: Atmosphere | Classic" chips. In Atmosphere mode the cloud preset and
  coverage controls are disabled with the note "clouds: coming with the takram clouds port".
- **Atmosphere mode**: `scene.backgroundNode = skyBackground()`,
  `scene.environmentNode = skyEnvironment()`, `AtmosphereLight` (see 4), RenderPipeline output
  `renderOutput(aerialPerspective(color, depth))`; our CloudSky, our PMREM bake and cloud shadows
  off.
- **Classic mode**: exactly today's path (CloudSky, DirectionalLight, bake scheduler, cloud
  shadows, sunExposure).
- **Fallback**: the atmosphere runtime is loaded with a dynamic import; if the import or
  `AtmosphereContext` construction throws, the effective mode is Classic and the card shows
  "Atmosphere unavailable — using Classic" with the error in the console. Pure decision
  `effectiveSky(requested, atmosphereOk)`.
- Switching modes at runtime is supported (materials rebuild once per switch; accepted).

## 3. Location and sun

- `location` store (`$lib/sim/stores/location.ts`): `{ preset, latitudeDeg, longitudeDeg,
  altitudeM }`, presets `lake-geneva (46.45, 6.60, 372)`, `mediterranean (43.10, 5.90, 0)`,
  `north-sea (54.00, 7.00, 0)`, `custom`; clamped (lat ±90, lon wrapped ±180, alt −100…5000);
  persisted.
- Pure `worldToECEF(lat, lon, alt): Matrix4` in `$lib/sim/atmosphere/frame.ts`: ENU→ECEF at the
  geodetic point (WGS84, `Ellipsoid.getEastNorthUpFrame`) × world→ENU (x=E, y=U, z=−N). The water
  plane y = 0 is the location's altitude.
- **Manual sun** (default): our `sunDirection(el, az)` (world) → ECEF by the frame's rotation →
  `sunDirectionECEF`; moon off (below horizon), stars off.
- **Real time**: environment store gains `sunMode: 'manual' | 'realtime'` and
  `realtimeOverride: string | null` (ISO datetime; null = now). Each second (and on change):
  `getECIToECEFRotationMatrix(date)` → `matrixECIToECEF`; sun and moon ECI directions → ECEF. The
  effective sun elevation for exposure/light colour is derived back from the ECEF sun in the local
  frame. Card: "Sun: Manual | Real time" chips; in real time, a datetime-local input (empty = now)
  and the sun sliders are disabled.

## 4. Lighting and exposure

- `AtmosphereLight(distance = 100)` targeting the vessel, same shadow camera/bias as today,
  `castShadow` always on, `indirect = false` (sky light comes from `skyEnvironment`).
- Our hull/foil/water materials are unchanged (their `receivedShadowNode` cloud term is 1 in
  Atmosphere mode because cumulus is off).
- Exposure in Atmosphere mode: `slider × atmosphereExposure(elevation)`, a log-linear knot table
  measured on `/viewer` exactly like `sunExposure` (target mean luma 110 by day → 35 at the
  horizon); night (real-time sun < −6°) uses the −6° knot.

## 5. Horizon

- Water gets a flat far ring (4 more tiles in a cross + corners, or one annulus) from the current
  outer edge (~270 m) to 20 km, using the same material (displacement is already faded to 0 at
  85 m, so the ring is flat and exact). The refraction prepass camera `far` covers it (camera far
  raised to 25 km; near stays 0.05 — verify depth precision on the hull; reversed depth if needed).

## 6. Testing

- vitest: `worldToECEF` (east/north/up columns map to the WGS84 local axes at the point, rotation
  orthonormal, origin at the geodetic ECEF position), manual sun → ECEF, real-time sun at a known
  date/place (e.g. 2026-06-21 12:00 local at Lake Geneva → elevation ≈ 66–67°), location/
  environment parse/clamp, `effectiveSky`, patched-import smoke test.
- svelte-autofixer, `npm run check` (7 pre-existing), `npm run build`.
- Visual (scratchpad WebGPU tool): Atmosphere vs Classic at noon/golden/sunset; real-time night at
  a date with the moon up (moon + stars visible); no horizon band; switching modes and the forced
  fallback (import failure simulated) work; frame time per quality.
