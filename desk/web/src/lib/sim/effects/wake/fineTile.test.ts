import { describe, expect, it } from 'vitest';
import { Mesh, MeshStandardMaterial, PerspectiveCamera, PlaneGeometry, Scene } from 'three';
// @ts-expect-error three's render list is internal (no types); the test runs its real opaque sort.
import RenderList from 'three/src/renderers/common/RenderList.js';
import { COARSE_RENDER_ORDER, FINE_RENDER_ORDER, FINE_SIZE, FINE_SPACING, FLANGE_DROP, FLANGE_W, fineTileCentre, fineTileGeometry, snapTile, wakeHeightFactor } from './fineTile';

describe('fine tile', () => {
    it('a (n+1)² grid plus a flange ring, all flagged wakeFine = 1', () => {
        const g = fineTileGeometry(FINE_SIZE, FINE_SPACING);
        const segs = Math.round(FINE_SIZE / FINE_SPACING), grid = (segs + 1) ** 2, ring = 4 * segs;
        expect(g.getAttribute('position').count).toBe(grid + ring);
        const fine = g.getAttribute('wakeFine');
        for (let i = 0; i < fine.count; i++) expect(fine.getX(i)).toBe(1);
        expect(g.index!.count).toBe(segs * segs * 6 + ring * 6);
    });
    // The seam with the coarse tiles (which discard inside the tile) cracked along the far edges: where
    // the coarse sea stands above the fine edge, a ray passes over the edge and under the coarse sheet
    // (a vertical skirt only covers a fine edge standing higher). The flange slopes out under the coarse
    // surface and catches that ray too.
    it('the flange: each border vertex copied FLANGE_W outwards (corners on both axes), FLANGE_DROP below', () => {
        const g = fineTileGeometry(FINE_SIZE, FINE_SPACING), half = FINE_SIZE / 2;
        const segs = Math.round(FINE_SIZE / FINE_SPACING), grid = (segs + 1) ** 2;
        const pos = g.getAttribute('position');
        let corners = 0;
        for (let i = grid; i < pos.count; i++) {
            const x = Math.abs(pos.getX(i)), z = Math.abs(pos.getZ(i));
            expect(pos.getY(i)).toBeCloseTo(-FLANGE_DROP, 6);
            expect(Math.max(x, z)).toBeCloseTo(half + FLANGE_W, 6);
            if (Math.abs(x - z) < 1e-6) corners++;
        }
        expect(corners).toBe(4);
        expect(FLANGE_DROP / FLANGE_W).toBeLessThanOrEqual(0.05);   // catches rays down to a 3° elevation
    });
    it('the flange faces up and out (its front face towards a camera above)', () => {
        const g = fineTileGeometry(FINE_SIZE, FINE_SPACING);
        const segs = Math.round(FINE_SIZE / FINE_SPACING), idx = g.index!, pos = g.getAttribute('position');
        const p = (k: number) => [pos.getX(k), pos.getY(k), pos.getZ(k)];
        for (let t = segs * segs * 6; t < idx.count; t += 3) {
            const [a, b, c] = [p(idx.getX(t)), p(idx.getX(t + 1)), p(idx.getX(t + 2))];
            const e1 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], e2 = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
            const ny = e1[2] * e2[0] - e1[0] * e2[2];
            expect(ny).toBeGreaterThan(0);
        }
    });
    it('snaps to its vertex grid (no shimmer as the boat moves)', () => {
        expect(snapTile(100000.123, 0.08)).toBeCloseTo(100000.16, 6);
        expect(snapTile(-3.99, 0.08)).toBeCloseTo(-4.0, 9);
    });
});

describe('wakeHeightFactor (Review Focus 5)', () => {
    it('the wake displaces only while it runs and the exact surface is off', () => {
        expect(wakeHeightFactor(1, false)).toBe(1);
        expect(wakeHeightFactor(1, true)).toBe(0);
        expect(wakeHeightFactor(0, false)).toBe(0);
    });
});

describe('fineTileCentre (spec §3)', () => {
    it("puts the boat a quarter of the tile from its front along the band's smoothed heading, snapped", () => {
        expect(fineTileCentre({ x: 100, z: 50 }, [1, 0], 0.08)).toEqual([snapTile(95, 0.08), snapTile(50, 0.08)]);
        expect(fineTileCentre({ x: 100, z: 50 }, [0, -1], 0.08)).toEqual([snapTile(100, 0.08), snapTile(55, 0.08)]);
    });
    // Final review #1: centring on the strut box put the boat at the tile's front edge with the 2048²
    // box (its centre 10.24 m astern): the run-up hump, the furrow depth and the 2 cm band were cut there.
    it("spans 5 m ahead to 15 m astern at cruise whatever the strut band's size (no band size enters)", () => {
        const [cx] = fineTileCentre({ x: 0, z: 0 }, [1, 0], 0.08);
        expect(cx + FINE_SIZE / 2).toBeCloseTo(5, 1);
        expect(cx - FINE_SIZE / 2).toBeCloseTo(-15, 1);
    });
    it('on the boat at rest (the heading eased to 0) or while no strut band runs (Review Focus 5)', () => {
        expect(fineTileCentre({ x: 100.03, z: -3.99 }, null, 0.08)).toEqual([snapTile(100.03, 0.08), snapTile(-3.99, 0.08)]);
        expect(fineTileCentre({ x: 100.03, z: -3.99 }, [0, 0], 0.08)).toEqual([snapTile(100.03, 0.08), snapTile(-3.99, 0.08)]);
    });
});

// The coarse tiles discard inside the fine tile's square (Water.svelte maskNode), but a WGSL discard
// still runs the whole water shader (a helper invocation, for the derivatives): when a coarse tile drew
// first, the square around the boat was shaded twice (1–2 ms at 2282×1352). Drawn after the fine tile,
// the coarse fragments there fail the depth test before shading. three sorts opaque items by distance,
// which flipped that order as the boat moved, so the order is forced.
describe('the water draw order (three\'s own opaque sort)', () => {
    it('the fine tile, then the coarse tiles, then the rest (seabed, vessel, terrain), whatever their distances', () => {
        const list = new RenderList({ getNode: () => null }, new Scene(), new PerspectiveCamera());
        list.begin();
        const g = new PlaneGeometry(), m = new MeshStandardMaterial();
        const push = (name: string, renderOrder: number, z: number) => {
            const o = new Mesh(g, m);
            o.name = name;
            o.renderOrder = renderOrder;
            list.push(o, g, m, 0, z, null, null);
        };
        push('seabed', 0, 0.1);                                   // nearest
        push('coarse', COARSE_RENDER_ORDER, 0.2);
        push('fine', FINE_RENDER_ORDER, 0.9);                     // farthest
        list.sort();
        expect(list.opaque.map((r: { object: Mesh }) => r.object.name)).toEqual(['fine', 'coarse', 'seabed']);
    });
});
