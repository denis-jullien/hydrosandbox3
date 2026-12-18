import { describe, expect, it } from 'vitest';
import { BoxGeometry, BufferAttribute, ConeGeometry, Group, Matrix4, Mesh, MeshBasicMaterial, Vector3 } from 'three';
import { URDFLink, URDFVisual } from 'urdf-loader/src/URDFClasses.js';
import { HULL_CELLS, HullMap, hullTriangles, vesselPose } from './hullMap';

/** A mesh in a URDF link's visual (it keeps its placement). */
const inLink = (m: Mesh): URDFLink => {
    const l = new URDFLink(), v = new URDFVisual();
    v.add(m);
    l.add(v);
    return l;
};
/** A lifting surface: in a link's visual, with the sim's panel sidecar (description.ts). */
const surface = (m: Mesh): URDFLink => {
    m.geometry.setAttribute('panel', new BufferAttribute(new Uint16Array(m.geometry.getAttribute('position').count), 1));
    return inLink(m);
};
const yRange = (tris: Float32Array) => {
    let lo = Infinity, hi = -Infinity;
    for (let i = 1; i < tris.length; i += 3) { lo = Math.min(lo, tris[i]); hi = Math.max(hi, tris[i]); }
    return [lo, hi];
};

/** Boat-local triangles of an axis-aligned box. */
function box(x0: number, x1: number, y0: number, y1: number, z0: number, z1: number): Float32Array {
    const g = new BoxGeometry(x1 - x0, y1 - y0, z1 - z0).translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2).toNonIndexed();
    return new Float32Array(g.getAttribute('position').array);
}

describe('HullMap', () => {
    const map = new HullMap(box(-1.5, 1.5, 0.3, 0.8, -0.6, 0.6));
    it('holds the hull bottom and top over its footprint, empty outside', () => {
        expect(map.bottomAt(0, 0)).toBeCloseTo(0.3, 6);
        expect(map.topAt(0, 0)).toBeCloseTo(0.8, 6);
        expect(map.bottomAt(1.4, -0.5)).toBeCloseTo(0.3, 6);
        expect(map.bottomAt(2, 0)).toBe(Number.POSITIVE_INFINITY);
        expect(map.bottomAt(0, 0.9)).toBe(Number.POSITIVE_INFINITY);
        expect(map.nx).toBe(HULL_CELLS);
    });
    it('pushes a point inside out through the nearer face, with that face normal', () => {
        const p = new Vector3(0, 0.35, 0), n = new Vector3();
        expect(map.pushOut(p, n)).toBe(true);
        expect(p.y).toBeLessThan(0.3);
        expect(n.y).toBeCloseTo(-1, 6);
        const q = new Vector3(0.2, 0.75, 0.1);
        expect(map.pushOut(q, n)).toBe(true);
        expect(q.y).toBeGreaterThan(0.8);
        expect(n.y).toBeCloseTo(1, 6);
    });
    it('water arriving from below leaves through the bottom even when nearer the top', () => {
        const p = new Vector3(0, 0.75, 0), n = new Vector3();
        expect(map.pushOut(p, n, true)).toBe(true);
        expect(p.y).toBeLessThan(0.3);
        expect(n.y).toBeCloseTo(-1, 6);
    });
    it('leaves points outside the hull alone', () => {
        const p = new Vector3(0, 0.2, 0), n = new Vector3();
        expect(map.pushOut(p, n)).toBe(false);
        expect(p.y).toBe(0.2);
        expect(map.pushOut(new Vector3(3, 0.5, 0), n)).toBe(false);
    });
    it('a sloped bottom gives a tilted normal', () => {
        // Wedge: bottom rising from y 0.2 at x = −1 to 0.6 at x = 1 (two triangles), top flat at 1.
        const w = new Float32Array([
            -1, 0.2, -0.5, 1, 0.6, -0.5, 1, 0.6, 0.5, -1, 0.2, -0.5, 1, 0.6, 0.5, -1, 0.2, 0.5,
            -1, 1, -0.5, 1, 1, -0.5, 1, 1, 0.5, -1, 1, -0.5, 1, 1, 0.5, -1, 1, 0.5,
        ]);
        const m = new HullMap(w);
        expect(m.bottomAt(0, 0)).toBeCloseTo(0.4, 2);
        const p = new Vector3(0, 0.42, 0), n = new Vector3();
        expect(m.pushOut(p, n)).toBe(true);
        expect(n.y).toBeLessThan(0);
        expect(n.x).toBeGreaterThan(0.1);                  // the bottom faces down and toward +x (it rises that way)
    });
});

// The hull as the URDF states it (vessel/parts): every visual mesh without the sim's panel sidecar
// (a glb hull's pieces, whatever their shape), not the lifting surfaces or the viewer's overlays.
describe('hullTriangles', () => {
    it('takes every hull mesh, not the lifting surfaces or overlays reaching below it', () => {
        const root = new Group();
        const mat = new MeshBasicMaterial();
        const hull = new Mesh(new BoxGeometry(3, 0.5, 1.2), mat);
        hull.position.set(0, 0.55, 0);
        const cabin = new Mesh(new BoxGeometry(1, 0.4, 0.8), mat);
        cabin.position.set(0, 1, 0);
        const strut = new Mesh(new BoxGeometry(0.1, 1, 0.02), mat);
        strut.position.set(1, 0, 0);
        const cone = new Mesh(new ConeGeometry(0.1, 0.6), mat);        // a range-sensor overlay
        cone.position.set(-1, 0, 0);
        const hullLink = inLink(hull);
        hullLink.add(cone);
        root.add(hullLink, inLink(cabin), surface(strut));
        root.position.set(100, 0, -50);
        root.updateMatrixWorld(true);
        const { tris } = hullTriangles(root)!;
        let minX = Infinity;
        for (let i = 0; i < tris.length; i += 3) minX = Math.min(minX, tris[i]);
        const [minY, maxY] = yRange(tris);
        expect(minY).toBeCloseTo(0.3, 6);                  // the strut (down to −0.5) and the cone left out
        expect(maxY).toBeCloseTo(1.2, 6);                  // the cabin kept
        expect(minX).toBeCloseTo(-1.5, 6);                 // boat frame, not world
    });

    it('a hull piece reaching below the largest (a glb fin box, a keel) is hull too', () => {
        const root = new Group();
        const mat = new MeshBasicMaterial();
        const hull = new Mesh(new BoxGeometry(3, 0.5, 1.2), mat);
        hull.position.set(0, 0.55, 0);
        const keel = new Mesh(new BoxGeometry(0.4, 0.3, 0.02), mat);
        keel.position.set(0, 0.2, 0);
        root.add(inLink(hull), inLink(keel));
        root.updateMatrixWorld(true);
        expect(yRange(hullTriangles(root)!.tris)[0]).toBeCloseTo(0.05, 6);
    });

    it('without any sidecar (a URDF not from the sim): every visual mesh', () => {
        const root = new Group();
        const mat = new MeshBasicMaterial();
        const hull = new Mesh(new BoxGeometry(3, 0.5, 1.2), mat);
        hull.position.set(0, 0.55, 0);
        const strut = new Mesh(new BoxGeometry(0.1, 1, 0.02), mat);
        strut.position.set(1, 0, 0);
        root.add(inLink(hull), inLink(strut));
        root.updateMatrixWorld(true);
        expect(yRange(hullTriangles(root)!.tris)[0]).toBeCloseTo(-0.5, 6);
    });
});

describe('hullTriangles (z-up vessel, as URDF)', () => {
    it('builds the map in a frame whose y is the boat\'s up, and maps back to the world', () => {
        const root = new Group();
        const mat = new MeshBasicMaterial();
        // Content modelled z-up: the hull 3 m along x, 1.2 m along y, bottom at z = 0.3.
        const hull = new Mesh(new BoxGeometry(3, 1.2, 0.5), mat);
        hull.position.set(0, 0, 0.55);
        root.add(inLink(hull));
        root.rotation.x = -Math.PI / 2;                   // z-up → three's y-up
        root.position.set(5, 0, 7);
        root.updateMatrixWorld(true);
        const { tris, frame } = hullTriangles(root)!;
        const map = new HullMap(tris);
        expect(map.bottomAt(0, 0)).toBeCloseTo(0.3, 5);
        expect(map.topAt(0, 0)).toBeCloseTo(0.8, 5);
        // A world point just above the hull bottom, pushed out, lands just under it in the world.
        const toWorld = root.matrixWorld.clone().multiply(frame);
        const toMap = toWorld.clone().invert();
        const p = new Vector3(5.2, 0.35, 7).applyMatrix4(toMap), n = new Vector3();
        expect(map.pushOut(p, n, true)).toBe(true);
        p.applyMatrix4(toWorld);
        expect(p.y).toBeLessThan(0.3);
        expect(p.y).toBeGreaterThan(0.29);
    });
});

describe('vesselPose (review fix: the hull where the vessel is this frame)', () => {
    it('uses the vessel moved since three last refreshed its world matrix', () => {
        const root = new Group();
        root.updateMatrixWorld(true);
        root.position.set(5, 0, -2);                        // moved, not refreshed yet
        const out = vesselPose(root, new Matrix4(), new Matrix4());
        expect(new Vector3().setFromMatrixPosition(out).toArray()).toEqual([5, 0, -2]);
    });
});
