import { describe, expect, it } from 'vitest';
import { BoxGeometry, BufferGeometry, CylinderGeometry, SphereGeometry } from 'three';
import { mergeVertices, toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { smoothHullGeometry } from './geometry';

/** A sphere as an STL arrives: triangle soup, position and flat facet normals only. */
const stlSphere = (radius: number, widthSegments: number, heightSegments: number): BufferGeometry => {
    const g = new SphereGeometry(radius, widthSegments, heightSegments).toNonIndexed();
    g.deleteAttribute('uv');
    g.deleteAttribute('normal');
    g.computeVertexNormals();
    return g;
};

const normalAt = (g: ReturnType<typeof smoothHullGeometry>, i: number) => {
    const n = g.getAttribute('normal');
    return [n.getX(i), n.getY(i), n.getZ(i)];
};

describe('smoothHullGeometry', () => {
    it('keeps 90° edges crisp (cube vertex normals stay on the face axes) and indexes the result', () => {
        const g = smoothHullGeometry(new BoxGeometry(1, 1, 1).toNonIndexed());
        expect(g.index).not.toBeNull();
        for (let i = 0; i < g.getAttribute('normal').count; i++) {
            const n = normalAt(g, i).map(Math.abs).sort((a, b) => b - a);
            expect(n[0]).toBeCloseTo(1);
            expect(n[1]).toBeCloseTo(0);
        }
    });

    it('smooths a faceted curved surface (cylinder side normals ≈ radial)', () => {
        // 16 segments (22.5° apart, under the 30° crease): flat facet normals miss radial by up to
        // sin 11.25° ≈ 0.195 at a vertex; toCreasedNormals averages per triangle (a ring vertex
        // touches 2 triangles of one quad, 1 of the next) so smooth normals sit ≈ 3.75° (0.065)
        // off radial — hence the 0.1 bound, which a flat-shaded result fails.
        const src = new CylinderGeometry(0.5, 0.5, 1, 16, 1, true).toNonIndexed();
        const g = smoothHullGeometry(src);
        const pos = g.getAttribute('position');
        for (let i = 0; i < pos.count; i++) {
            const [nx, ny, nz] = normalAt(g, i);
            const r = Math.hypot(pos.getX(i), pos.getZ(i));
            expect(ny).toBeCloseTo(0, 5);
            expect(Math.abs(nx - pos.getX(i) / r)).toBeLessThan(0.1);
            expect(Math.abs(nz - pos.getZ(i) / r)).toBeLessThan(0.1);
        }
        expect(pos.count).toBeLessThan(src.getAttribute('position').count);
    });

    it("matches three's weld → creased normals → weld pipeline corner for corner on a coarse mesh", () => {
        // 1 m sphere, 24 × 12: no two distinct vertices within 1 cm, where toCreasedNormals' 1 cm
        // position hash and an exact weld agree.
        const src = stlSphere(1, 24, 12);
        const ref = mergeVertices(toCreasedNormals(mergeVertices(src), Math.PI / 6)).toNonIndexed();
        const got = smoothHullGeometry(src).toNonIndexed();
        const [rp, rn, gp, gn] = [ref.getAttribute('position'), ref.getAttribute('normal'), got.getAttribute('position'), got.getAttribute('normal')];
        expect(gp.count).toBe(rp.count);
        for (let i = 0; i < rp.count; i++) {
            for (const [a, b] of [[rp, gp], [rn, gn]]) {
                expect(b.getX(i)).toBeCloseTo(a.getX(i), 6);
                expect(b.getY(i)).toBeCloseTo(a.getY(i), 6);
                expect(b.getZ(i)).toBeCloseTo(a.getZ(i), 6);
            }
        }
    });

    it('smooths a fine 300k-triangle mesh (≈ 1.8 mm spacing, like the hull) in under 1.5 s', () => {
        const src = stlSphere(0.15, 500, 300);
        expect(src.getAttribute('position').count / 3).toBeGreaterThan(290_000);
        const t0 = performance.now();
        const g = smoothHullGeometry(src);
        const ms = performance.now() - t0;
        expect(g.index).not.toBeNull();
        expect(ms).toBeLessThan(1500);
    }, 120_000);
});
