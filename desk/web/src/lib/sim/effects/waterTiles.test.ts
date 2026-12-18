import { describe, expect, it } from 'vitest';
import { FLAT_TILES, SUBDIVIDED_TILES, TILE_GRID, TILE_SIZE, flatTilesGeometry } from './waterTiles';

// The 40 flat tiles (the outer ring and the far rings to the horizon, 2 triangles each) were 40 draws
// of the water's main-pass draws; merged they are one (three's per-draw CPU cost, ≈ 20 µs each).
describe('the water tiles', () => {
    it('every tile is either subdivided (its own mesh, frustum-culled) or flat (merged)', () => {
        expect(SUBDIVIDED_TILES.length + FLAT_TILES.length).toBe(TILE_GRID.length);
        expect(SUBDIVIDED_TILES.every((t) => t.sub > 0)).toBe(true);
        expect(FLAT_TILES.every((t) => t.sub === 0)).toBe(true);
        expect(FLAT_TILES).toHaveLength(40);
    });
    it('the merged geometry covers each flat tile\'s square, upward, flagged coarse (wakeFine 0)', () => {
        const g = flatTilesGeometry();
        const pos = g.getAttribute('position');
        expect(pos.count).toBe(FLAT_TILES.length * 4);
        const f = (v: number) => (Math.round(v * 1000) / 1000 + 0).toFixed(3);   // + 0: no "-0.000"
        const corners = new Set<string>();
        for (let i = 0; i < pos.count; i++) corners.add(`${f(pos.getX(i))},${f(pos.getY(i))},${f(pos.getZ(i))}`);
        for (const t of FLAT_TILES) {
            const h = (TILE_SIZE * t.scale) / 2, cx = t.x * TILE_SIZE, cz = t.z * TILE_SIZE;
            for (const [sx, sz] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) expect(corners.has(`${f(cx + sx * h)},0.000,${f(cz + sz * h)}`)).toBe(true);
        }
        const n = g.getAttribute('normal');
        for (let i = 0; i < n.count; i++) expect(n.getY(i)).toBeCloseTo(1);
        const fine = g.getAttribute('wakeFine');
        expect(fine.count).toBe(pos.count);
        for (let i = 0; i < fine.count; i++) expect(fine.getX(i)).toBe(0);
        expect(g.index!.count).toBe(FLAT_TILES.length * 6);
    });
});
