# Google 3D Tiles terrain — design

Status: design approved in conversation (2026-09-30), awaiting spec review.
Branch: `google-3d-tiles` (from `sim-recording`, which holds the dock, the camera modes and the latest sea work).

## Why

The user wants the Valencia commercial harbour (39.43874° N, −0.31333° E) as a location. The open-data
terrain is flat there: AWS Terrarium gives **0.0 m** for the basin, the container terminal, the car
terminal quay and the breakwater (22.7 m in the city, 269 m in the hills west), and the imagery south of
IGN France's box is the 10 m Sentinel-2 mosaic. Draped at 0 m, the harbour would be a blurry photo at the
waterline, mostly under the simulated sea. Google's Photorealistic 3D Tiles model the quays, cranes,
moored ships and buildings. 3d-tiles-renderer 0.5.3 (already a dependency) ships `GoogleCloudAuthPlugin`
and a Google attributions manager. takram's three-geospatial repo (whose atmosphere and geodetic frame
this app already uses) has a vanilla WebGPU example of Google's tiles under its atmosphere
(storybook-webgpu/src/atmosphere/Vanilla-3DTilesRenderer.tsx, MIT): this design follows it — lit
photogrammetry on creased normals, Draco, tile compression.

## Decisions (from the conversation)

- **Source:** Google Photorealistic 3D Tiles, as an alternative terrain source — not PNOA imagery.
- **Key:** entered in the Graphics panel, stored in this browser only (localStorage), never in the repo.
- **Token (2026-10-01):** the field takes a **Cesium ion token** or a Google Maps key, told apart by shape
  (an ion token is a JWT: `eyJ…` in three dotted parts). An ion token signs in through Cesium ion
  (`CesiumIonAuthPlugin`, asset `2275207` = Google Photorealistic 3D Tiles), which answers with Google's
  root and a key and registers Google's session plugin itself; the same tiles, levelling and credits
  follow. Why: takram's hosted examples load the tiles with their own key baked into the build, or an
  ion token — no Google Cloud billing account needed with ion's allowance.
- **Coverage:** one terrain source at a time, chosen in Graphics — **Open data** (today's) or **Google 3D**
  (their mesh worldwide, hills included). No seam, no mixing.
- **Location:** a **Valencia harbour** preset at the user's coordinates, altitude 0.

## Architecture

A new `GoogleTilesLayer` (src/lib/sim/terrain/googleTilesLayer.ts) beside `TerrainLayer`, not a
generalisation of it: the two differ in material (lit vs unlit), levelling (sea-level vs ellipsoid
heights), clipping and attribution. `Terrain.svelte` mounts the layer the source setting names; both
share the local-frame placement (world → ECEF inverse, times a lift).

```
Graphics panel ──► terrainSource store { source: 'open' | 'google', token }   (localStorage)
                        │
Terrain.svelte ──► TerrainLayer (open)  |  GoogleTilesLayer (google, key set)
                        │                        │
                        └── local frame + lift ──┘──► scene (TERRAIN_LAYER)
GoogleTilesLayer ──► status store (idle | loading | streaming | error: reason) ──► Graphics panel
                 ──► attributions ──► GoogleAttribution overlay (viewer, bottom-right)
```

### 1. Settings

- `src/lib/sim/stores/terrainSource.ts`: `{ source: 'open' | 'google'; token: string }`, persisted per
  browser (`fcs-terrain-source`), parsed defensively (unknown source → 'open', non-string token → ''; a
  `googleKey` saved before the token field is read as the token); `tilesTokenKind(token)` → 'ion' | 'google'.
- Graphics → Scene, under the existing **terrain** chip (the terrain toggle and its Atmosphere-only rule
  unchanged): a source choice **open data / Google 3D**, and when Google 3D is chosen a masked **API key**
  field with a show/hide toggle, plus the layer's status line.
- `LOCATION_PRESETS` gains `'valencia-harbour': { latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 }`
  (the chip reads "valencia harbour").

### 2. The layer

- `TilesRenderer` on `https://tile.googleapis.com/v1/3dtiles/root.json`, with
  `GoogleCloudAuthPlugin({ apiToken: key, autoRefreshToken: true, useRecommendedSettings: true })`,
  `GLTFExtensionsPlugin` with a `DRACOLoader` (decoder from `https://www.gstatic.com/draco/v1/decoders/`,
  as takram's example), `TileCompressionPlugin`, and the same `TilesFadePlugin` fade as today's terrain.
- **Normals:** Google's tiles carry none; each tile's meshes get creased normals (three's
  `toCreasedNormals`, crease angle 30°, as takram's `TileCreasedNormalsPlugin`).
- **Material** (swapped in `processTileModel`, as `TerrainMaterialPlugin` does): lit like today's terrain —
  the tile's texture on a rough dielectric (`MeshStandardNodeMaterial`, roughness 1, metalness 0), lit by
  the scene's takram `AtmosphereLight` (sun and sky at the sim's time of day, as the boat), receiving the
  cloud shadows and the boat's shadow; the photographed shadows stay in the texture. The main view's haze
  comes from takram's aerial perspective pass (it reads depth), the water's mirror gets the terrain's
  mirror haze (`mirrorHazeFor`), as today's terrain.
- **Clip:** fragments below **0.3 m** above our water plane (local y < 0.3) are discarded: the simulated
  waves replace Google's photographed sea; quays (≈2–3 m), breakwaters, cranes and ships stay.
  **Flat water (2026-10-01):** Google's photographed water is not flat — measured at Valencia its flat
  surfaces read −1…+1.2 m around the level (two photogrammetry levels at −0.7 and +0.5 m, patches
  higher further out; finer detail does not change it), so half of it beyond 500 m stood above the 0.3 m
  clip as pale patches over our waves. Google's tiles (not the open data) also discard **flat** surfaces
  (world normal within ≈ 25° of up) below **1.2 m**; steep faces (quay walls, hulls, rocks) keep the 0.3 m
  clip, quay tops (+1.4 m and up) stay. Cost: flat things lower than 1.2 m (pontoons, beaches, small
  boats' decks) go under our water too.
- Rendered on `TERRAIN_LAYER` (receiving shadows, casting none), so the water's mirror and the shadow
  cameras treat it as today's terrain.
- `errorTarget` starts at Google's recommended value (set by `useRecommendedSettings`); tuned live.

### 3. Levelling

Google's heights are WGS84 ellipsoidal; the local frame needs its sea at y = 0 (the geoid is ~50 m above
the ellipsoid at Valencia, and differs elsewhere). The layer is placed in the local frame with lift 0 and
kept hidden; it casts rays straight down at the location's world point — the map anchor, where the frame
maps the location (not the world origin: the anchor is wherever the boat was when anchored) — and at four
points 30 m around it (all expected over water: the location is where the vessel floats), and applies
lift = −(median hit height). While levelling, a second camera registered with the tiles renderer looks
straight down on the location (400 m up, 15°, 2048 px), so its tiles refine to full detail wherever the
view camera is (the source can be switched mid-session, kilometres from the anchor); it is dropped once
levelled. A reading counts only with nothing left to load, and two such readings a second apart must agree
within 5 cm (a coarse tile about to refine, or a fading parent, is not the sea). After 30 attempts without
that — counted once the root tileset is in, one a second as they actually run, so a page frozen by shader
compiles or a slow sign-in spends none (a wall-clock limit gave up before the tileset had loaded when the
Graphics panel opened during start-up) — the layer is placed at the latest reading, or — with none — shown with lift 0 and "sea level not found"
in the status line. A location change re-measures. Pure function: `seaLiftFrom(hits: number[]): number | null`.
(Measured at Valencia: −50.57 m, identical on a reload, a mid-session switch and a relocation, with a
Google key and through Cesium ion; around it Google's water reads 0 and −1 m (two photogrammetry levels,
the lower hidden under ours), the quays and yards +1.5…3 m, the container stacks ≈ 6 m.)

### 4. Attribution

While Google 3D is on, `GoogleAttribution.svelte` shows, in the viewer's bottom-right corner (the
Actuators card holds the bottom-left), the **Google Maps** logo (the policies' current logo, ≥ 16 px high;
Google's official white asset in static/attribution), the **Cesium ion** logo when the tiles come through
ion (Cesium's attribution guide: shown prominently; CesiumJS's ion-credit.png) and the current data credits from the tiles renderer's attributions (updated as tiles change), as
Google's Map Tiles terms require. Pointer-transparent, small, readable over sky and water.

### 5. Failures

- No key: Google 3D can be selected, but the layer does not start; the status says "enter an API key" and
  the Open data terrain shows meanwhile.
- A rejected key (the session request 403s), a network failure or no Map Tiles API: the status shows the
  reason and the Open data terrain shows instead, until the key or source changes.
- Changing the key restarts the layer.

## Testing

- Unit: the settings store (defaults, persistence, parsing bad data); `seaLiftFrom` (median, too few
  hits, outliers); the clip height constant used by the material; the attribution text assembly; the
  fallback decision (key, error → which layer mounts).
- Component: the Graphics panel's source choice, key field (masked, show/hide, saved) and status line.
- Live (needs the user's key in the test browser — entered in the panel of the visible test window, or
  read from an environment variable for the run; never in the chat or the repo): at Valencia harbour,
  the quays and cranes stand above the waves, the photographed sea is gone, the attribution shows, the
  layer is level (a quay's height ≈ 2–3 m), and switching back to Open data restores today's terrain.

## Out of scope

PNOA or other imagery for the open-data source; mixing sources by distance; caching tiles (Google's
terms forbid it beyond the session); relighting in post (takram's aerial-perspective lighting — the
light-source lighting above is enough); the creased normals in a worker (main thread first: moved if tiles
stutter); other 3D tile providers.

## Open questions and risks

- **Pricing:** Google's current Map Tiles pricing and free allowance were not checked; the user reviews
  them in the Google Cloud console before enabling billing.
- **Terms:** attribution as above; no extraction or offline storage of the data.
- **Close range:** photogrammetry texel size (~10–15 cm) seen from a boat camera 2–5 m away may look
  soft; acceptable, noted for the live check.
- **Double shading:** the textures hold the photographed sun and shadows; lit again by our sun they may
  look darker or doubly shaded at low sun; takram's example accepts it; checked live.
- **Normals cost:** creased normals on the main thread per loaded tile may stutter while streaming.
- **Performance:** Google's tiles are heavier than Terrarium; the error target is the lever.
