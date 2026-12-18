# The map anchor and the WASTED jump — design

**Goal:** the boat always sails on the chosen location's water, however long the simulator runs. When
it gets too far from the location or runs onto land, the viewer — never the simulator — re-anchors the
map so the boat is back at the location, and hides the jump behind a GTA V style "wasted" screen.

**Today:** the location (lat, lon, altitude) is fixed to the simulator's world origin
(`AtmosphereSky.svelte`: `frame = worldToECEF(location)`; the atmosphere, clouds, sun and terrain derive
from it). The simulator runs for hours: its boat drifts tens to hundreds of km from the origin — onto
land (the terrain's "walls") or so far that the flat local world and the globe disagree by kilometres
(at 188 km the camera is ~1.8 km below the ellipsoid: the clouds and terrain vanish).

**Unchanged:** the simulator and everything it is sent (setpoints, parameters); world coordinates (the
vessel, water, wake, spray and trail stay where they are); the location store (the user's chosen place);
the Classic sky (no geography).

## 1. The anchor

- A session-only store `mapAnchor`: the world position (x, z) that maps onto the location. Not
  persisted, never sent.
- The frame becomes `frame = worldToECEF(location) × translate(−x, 0, −z)`: the anchor point sits at the
  location, directions (sun, moon, axes) are unchanged (a translation).
- The anchor is set, silently, to the boat's world position at the first pose after the Atmosphere sky
  mounts and whenever the location changes: the boat starts at the chosen place (today's 188 km case
  loads at the location).

## 2. When it jumps (the Atmosphere sky only)

- **Too far:** the boat's horizontal distance from the anchor exceeds `ANCHOR_LIMIT_M` = 15 km (the
  flat water floods ≈ 18 m of distant shore there: ρ² / 2R).
- **On land** (terrain on): every 2 s, or after 50 m travelled, the viewer reads the DEM under the boat —
  the boat's geodetic position through the anchored frame, the z12 Terrarium pixel there (bilinear, the
  same tiles the terrain streams, browser-cached) — and compares it with the water level the terrain
  measured at the location (`TerrainLayer`, published). On land when the ground is more than
  `LAND_MARGIN_M` = 2 m above it. A failed read counts as water (no jump).
- The jump moves the anchor to the boat's current position: the boat is back on the location's water,
  the terrain and clouds redraw around it. After a jump the checks restart from the new anchor.

## 3. The WASTED overlay

- A CSS overlay over the canvas (the HUD layer of `/viewer`), GTA V style: the screen fades to grey
  (desaturated, slightly darker) over `FADE_IN` = 0.8 s, a translucent dark band holds a large red
  "wasted" in a heavy serif (no external font: Pricedown's licence is unclear), it holds `HOLD` = 1.5 s,
  then fades out over `FADE_OUT` = 0.8 s.
- The jump happens once, when the screen is fully grey (t = `FADE_IN`): the terrain swap is hidden.
- Purely visual: the simulator and the viewer keep running. A jump requested while one is showing is
  ignored.

## Performance

- One cached tile read every 2 s at most, a few matrix operations per frame; the overlay is CSS.

## Testing and acceptance

**Unit tests (vitest):**
- the jump rule: beyond 15 km, or on land (DEM more than 2 m above the level); not on water nearby; a
  failed DEM read is water;
- the anchored frame: the anchor maps onto the location's ECEF point, directions are unchanged;
- the DEM read at a point: its tile and pixel, the bilinear blend of the four pixels, decoded;
- the overlay timeline: grey and text rise over 0.8 s, hold, fall; the jump fires exactly once, at full
  grey.

**On the GPU:** with the simulator's boat far from its origin (as today), `/viewer` loads with the boat
at the location, the clouds and terrain present; a forced jump shows the overlay (grey, band, "wasted"),
the terrain and clouds redrawn behind it, no console errors.
