// The hull as the spray sees it: a 2.5D height map in the boat frame — per cell of a square grid
// over the hull's footprint, its bottom and top — rasterised on the CPU once per vessel from the hull
// as the URDF states it (vessel/parts: every visual mesh without the sim's panel sidecar — a glb hull's
// pieces —, not the lifting surfaces or the viewer's overlays). The fluid
// spray's solver (fluid/p4a, hullPush) pushes water found inside out through the face it came from
// (absorbing it when the push is deep); pushOut is its CPU mirror without the absorption.
import { Matrix4, Quaternion, Vector3, type BufferGeometry, type Object3D } from 'three';
import { vesselParts } from '$lib/vessel/parts';

export const HULL_CELLS = 160;
/** How far outside the face a pushed point lands (m; as the WGSL hullPush). */
const SKIN = 0.002;
/** Empty cells: bottom above any top. */
const EMPTY = 1e6;

export class HullMap {
    readonly nx = HULL_CELLS;
    readonly nz = HULL_CELLS;
    readonly x0: number;
    readonly z0: number;
    readonly cell: number;
    /** (bottom, top) per cell, x fastest; empty cells (EMPTY, −EMPTY). */
    readonly data: Float32Array;

    /** tris: boat-frame triangles (9 floats each). */
    constructor(tris: Float32Array) {
        let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;
        for (let i = 0; i < tris.length; i += 3) {
            minX = Math.min(minX, tris[i]); maxX = Math.max(maxX, tris[i]);
            minZ = Math.min(minZ, tris[i + 2]); maxZ = Math.max(maxZ, tris[i + 2]);
        }
        const n = HULL_CELLS;
        this.cell = (Math.max(maxX - minX, maxZ - minZ, 1e-3) * 1.02) / n;
        this.x0 = (minX + maxX) / 2 - (n * this.cell) / 2;
        this.z0 = (minZ + maxZ) / 2 - (n * this.cell) / 2;
        const d = (this.data = new Float32Array(n * n * 2));
        for (let i = 0; i < n * n; i++) { d[2 * i] = EMPTY; d[2 * i + 1] = -EMPTY; }
        const put = (i: number, k: number, y: number) => {
            const c = 2 * (k * n + i);
            if (y < d[c]) d[c] = y;
            if (y > d[c + 1]) d[c + 1] = y;
        };
        for (let t = 0; t + 8 < tris.length; t += 9) {
            const ax = tris[t], ay = tris[t + 1], az = tris[t + 2];
            const bx = tris[t + 3], by = tris[t + 4], bz = tris[t + 5];
            const cx = tris[t + 6], cy = tris[t + 7], cz = tris[t + 8];
            // The vertices themselves (walls and triangles smaller than a cell).
            for (const [x, y, z] of [[ax, ay, az], [bx, by, bz], [cx, cy, cz]]) {
                const i = this.ix(x), k = this.iz(z);
                if (i >= 0 && k >= 0) put(i, k, y);
            }
            // Cell centres inside the triangle's footprint (barycentric, inclusive).
            const area = (bx - ax) * (cz - az) - (cx - ax) * (bz - az);
            if (Math.abs(area) < 1e-12) continue;
            const i0 = Math.max(0, this.ix(Math.min(ax, bx, cx), true)), i1 = Math.min(n - 1, this.ix(Math.max(ax, bx, cx), true));
            const k0 = Math.max(0, this.iz(Math.min(az, bz, cz), true)), k1 = Math.min(n - 1, this.iz(Math.max(az, bz, cz), true));
            for (let k = k0; k <= k1; k++) {
                const z = this.z0 + (k + 0.5) * this.cell;
                for (let i = i0; i <= i1; i++) {
                    const x = this.x0 + (i + 0.5) * this.cell;
                    const w1 = ((x - ax) * (cz - az) - (cx - ax) * (z - az)) / area;
                    const w2 = ((bx - ax) * (z - az) - (x - ax) * (bz - az)) / area;
                    const w0 = 1 - w1 - w2;
                    if (w0 < -1e-6 || w1 < -1e-6 || w2 < -1e-6) continue;
                    put(i, k, w0 * ay + w1 * by + w2 * cy);
                }
            }
        }
    }

    private ix(x: number, clamp = false): number {
        const i = Math.floor((x - this.x0) / this.cell);
        return clamp ? i : i < 0 || i >= this.nx ? -1 : i;
    }

    private iz(z: number, clamp = false): number {
        const k = Math.floor((z - this.z0) / this.cell);
        return clamp ? k : k < 0 || k >= this.nz ? -1 : k;
    }

    private at(x: number, z: number, top: 0 | 1): number {
        const i = this.ix(x), k = this.iz(z);
        if (i < 0 || k < 0) return top ? Number.NEGATIVE_INFINITY : Number.POSITIVE_INFINITY;
        const v = this.data[2 * (k * this.nx + i) + top];
        return Math.abs(v) >= EMPTY ? (top ? Number.NEGATIVE_INFINITY : Number.POSITIVE_INFINITY) : v;
    }

    bottomAt(x: number, z: number): number {
        return this.at(x, z, 0);
    }

    topAt(x: number, z: number): number {
        return this.at(x, z, 1);
    }

    /** A boat-frame point inside the hull moves out through the nearer face (bottom / top), or the
     *  bottom when it came from below; `n` gets that face's outward normal. False (untouched) outside. */
    pushOut(p: Vector3, n: Vector3, fromBelow = false): boolean {
        const b = this.bottomAt(p.x, p.z), t = this.topAt(p.x, p.z);
        if (!(p.y > b && p.y < t)) return false;
        const h = this.cell;
        const slope = (top: 0 | 1, c: number) => {
            const f = (x: number, z: number) => {
                const v = this.at(x, z, top);
                return Number.isFinite(v) ? v : c;
            };
            return [(f(p.x + h, p.z) - f(p.x - h, p.z)) / (2 * h), (f(p.x, p.z + h) - f(p.x, p.z - h)) / (2 * h)];
        };
        if (fromBelow || p.y - b <= t - p.y) {
            const [gx, gz] = slope(0, b);
            n.set(gx, -1, gz).normalize();
            p.y = b - SKIN;
        } else {
            const [gx, gz] = slope(1, t);
            n.set(-gx, 1, -gz).normalize();
            p.y = t + SKIN;
        }
        return true;
    }
}

function visibleInTree(o: Object3D | null): boolean {
    for (let n = o; n; n = n.parent) if (!n.visible) return false;
    return true;
}

function localTriangles(g: BufferGeometry, m: Matrix4): Float32Array {
    const pos = g.getAttribute('position');
    const idx = g.getIndex();
    const count = idx ? idx.count : pos.count;
    const out = new Float32Array(count * 3);
    const v = new Vector3();
    for (let i = 0; i < count; i++) {
        v.fromBufferAttribute(pos, idx ? idx.getX(i) : i).applyMatrix4(m);
        out[3 * i] = v.x; out[3 * i + 1] = v.y; out[3 * i + 2] = v.z;
    }
    return out;
}

/** The hull's triangles (its visible meshes, vessel/parts: without any sidecar, every visual mesh) in
 *  the map frame: the vessel's frame turned so that its y is the vessel axis pointing up (URDF vessels
 *  are modelled z-up) — `frame` maps map-frame points into the vessel's frame; null without meshes. */
export function hullTriangles(root: Object3D): { tris: Float32Array; frame: Matrix4 } | null {
    root.updateMatrixWorld(true);
    // The vessel axis closest to the world's up (the boat is about level when this is built).
    const up = new Vector3(0, 1, 0).applyQuaternion(root.getWorldQuaternion(new Quaternion()).invert());
    const a = [Math.abs(up.x), Math.abs(up.y), Math.abs(up.z)];
    const axis = a[0] >= a[1] && a[0] >= a[2] ? new Vector3(Math.sign(up.x), 0, 0)
        : a[1] >= a[2] ? new Vector3(0, Math.sign(up.y), 0) : new Vector3(0, 0, Math.sign(up.z));
    const frame = new Matrix4().makeRotationFromQuaternion(new Quaternion().setFromUnitVectors(new Vector3(0, 1, 0), axis));
    const meshes = vesselParts(root).hull.filter((m) => visibleInTree(m));
    if (meshes.length === 0) return null;
    // World → map frame: frame⁻¹ · vessel⁻¹.
    const toBoat = new Matrix4().copy(frame).invert().multiply(new Matrix4().copy(root.matrixWorld).invert());
    const parts = meshes.map((m) => localTriangles(m.geometry, new Matrix4().multiplyMatrices(toBoat, m.matrixWorld)));
    const out = new Float32Array(parts.reduce((n, t) => n + t.length, 0));
    let o = 0;
    for (const t of parts) {
        out.set(t, o);
        o += t.length;
    }
    return { tris: out, frame };
}

/** The hull map frame's world matrix for the vessel as it is this frame: its world matrix refreshed
 *  first (the pose moved since three last refreshed it — else the hull lags a frame behind the drawn
 *  one, v·dt aft). */
export function vesselPose(root: Object3D, frame: Matrix4, out: Matrix4): Matrix4 {
    root.updateWorldMatrix(true, false);
    return out.multiplyMatrices(root.matrixWorld, frame);
}
