// The water's coarse tile grid (mirrors viewer/resources/grid_spawn_info.tres): concentric, vessel-centred
// — 1 dense centre tile + 8 medium ring tiles + 8 flat outer tiles at 3× scale, then flat far rings to the
// horizon. Subdivision drops from 199 (vertex spacing ≈ 5 cm) to 99 (mid distance) to 0 (flat). The group
// is scaled by GROUP_SCALE_XZ, pushing the footprint from ~90 m to ~540 m. The flat tiles (2 triangles
// each, never apart) are merged into one geometry: one draw instead of 40.
import { BufferAttribute, PlaneGeometry, type BufferGeometry } from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

export const TILE_SIZE = 10.05;
export const GROUP_SCALE_XZ = 6;
const FAR_RINGS = [9, 27, 81, 243];
const RING = [[-1, -1], [-1, 0], [-1, 1], [0, 1], [1, 1], [1, 0], [1, -1], [0, -1]];

export interface WaterTile { x: number; z: number; sub: number; scale: number }

export const TILE_GRID: readonly WaterTile[] = [
    { x:  0, z:  0, sub: 199, scale: 1 },
    { x: -1, z: -1, sub:  99, scale: 1 },
    { x: -1, z:  0, sub:  99, scale: 1 },
    { x: -1, z:  1, sub:  99, scale: 1 },
    { x:  0, z:  1, sub:  99, scale: 1 },
    { x:  1, z:  1, sub:  99, scale: 1 },
    { x:  1, z:  0, sub:  99, scale: 1 },
    { x:  1, z: -1, sub:  99, scale: 1 },
    { x:  0, z: -1, sub:  99, scale: 1 },
    { x: -3, z: -3, sub:   0, scale: 3 },
    { x: -3, z:  0, sub:   0, scale: 3 },
    { x: -3, z:  3, sub:   0, scale: 3 },
    { x:  0, z:  3, sub:   0, scale: 3 },
    { x:  3, z:  3, sub:   0, scale: 3 },
    { x:  3, z:  0, sub:   0, scale: 3 },
    { x:  3, z: -3, sub:   0, scale: 3 },
    { x:  0, z: -3, sub:   0, scale: 3 },
    // Flat far rings to the horizon (≈ (243 + 121.5) × 10.05 × 6 ≈ 22 km): without them the
    // takram sky's virtual ground showed as a dark band beyond the ~270 m water footprint.
    // Displacement is already faded to 0 at 85 m, so these stay flat and exact.
    ...FAR_RINGS.flatMap((s) => RING.map(([x, z]) => ({ x: x * s, z: z * s, sub: 0, scale: s }))),
];

/** Tiles with vertices to displace: a mesh each (frustum-culled). */
export const SUBDIVIDED_TILES = TILE_GRID.filter((t) => t.sub > 0);
/** Flat tiles: one merged geometry (flatTilesGeometry). */
export const FLAT_TILES = TILE_GRID.filter((t) => t.sub === 0);

/** Coarse tiles carry wakeFine = 0 (the strut band only displaces the fine tile). */
function markCoarse(g: BufferGeometry): BufferGeometry {
    g.setAttribute('wakeFine', new BufferAttribute(new Float32Array(g.getAttribute('position').count), 1));
    return g;
}

/** One tile's geometry for a subdivision (Godot's subdivide_width = N is N + 1 segments). */
export function tileGeometry(sub: number): PlaneGeometry {
    const segs = sub + 1;
    const g = new PlaneGeometry(TILE_SIZE, TILE_SIZE, segs, segs);
    g.rotateX(-Math.PI / 2);
    return markCoarse(g) as PlaneGeometry;
}

/** The flat tiles merged, each scaled and placed as its own mesh was (in the group's space). */
export function flatTilesGeometry(tiles: readonly WaterTile[] = FLAT_TILES): BufferGeometry {
    const parts = tiles.map((t) => {
        const g = new PlaneGeometry(TILE_SIZE, TILE_SIZE, 1, 1);
        g.rotateX(-Math.PI / 2);
        return g.scale(t.scale, 1, t.scale).translate(t.x * TILE_SIZE, 0, t.z * TILE_SIZE);
    });
    const merged = mergeGeometries(parts);
    for (const p of parts) p.dispose();
    return markCoarse(merged);
}
