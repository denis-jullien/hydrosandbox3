// STL meshes arrive as flat-shaded triangle soup. For the hull: smooth normals across edges flatter
// than the crease angle (curved panels read smooth, chines stay crisp), indexed. One pass over typed
// arrays: the corners welded at 0.1 mm (mergeVertices' tolerance), each corner's normal the sum of
// the unit normals of the faces around its vertex within the crease of its own face (as
// toCreasedNormals), corners with the same vertex and normal shared. three's weld → toCreasedNormals
// → weld took ~11 s on the ~311k-triangle hull: toCreasedNormals groups positions in 1 cm cells,
// and where the hull is finer than that every corner scans the faces of its whole cell.

import { BufferAttribute, BufferGeometry } from 'three';

/** Weld resolution (1 / m): 0.1 mm. */
const WELD = 1e4;

export function smoothHullGeometry(geometry: BufferGeometry, creaseDeg = 30): BufferGeometry {
    const soup = geometry.index ? geometry.toNonIndexed() : geometry;
    const attr = soup.getAttribute('position');
    const corners = attr.count - (attr.count % 3);
    const faces = corners / 3;
    const p = new Float32Array(corners * 3);
    for (let i = 0; i < corners; i++) {
        p[3 * i] = attr.getX(i);
        p[3 * i + 1] = attr.getY(i);
        p[3 * i + 2] = attr.getZ(i);
    }

    // Unit face normals, (c − b) × (a − b) (toCreasedNormals' winding).
    const fn = new Float64Array(faces * 3);
    for (let f = 0; f < faces; f++) {
        const o = 9 * f;
        const v1x = p[o + 6] - p[o + 3], v1y = p[o + 7] - p[o + 4], v1z = p[o + 8] - p[o + 5];
        const v2x = p[o] - p[o + 3], v2y = p[o + 1] - p[o + 4], v2z = p[o + 2] - p[o + 5];
        const nx = v1y * v2z - v1z * v2y, ny = v1z * v2x - v1x * v2z, nz = v1x * v2y - v1y * v2x;
        const inv = 1 / (Math.sqrt(nx * nx + ny * ny + nz * nz) || 1);
        fn[3 * f] = nx * inv;
        fn[3 * f + 1] = ny * inv;
        fn[3 * f + 2] = nz * inv;
    }

    // Weld: each corner's vertex id through an open-addressed table of quantized positions.
    const vid = new Int32Array(corners);
    const q = new Float64Array(corners * 3);
    let size = 1;
    while (size < corners * 2) size <<= 1;
    const mask = size - 1;
    const table = new Int32Array(size);                                  // id + 1, 0 = empty
    let vertices = 0;
    for (let i = 0; i < corners; i++) {
        const qx = Math.round(p[3 * i] * WELD), qy = Math.round(p[3 * i + 1] * WELD), qz = Math.round(p[3 * i + 2] * WELD);
        let slot = (Math.imul(qx, 73856093) ^ Math.imul(qy, 19349663) ^ Math.imul(qz, 83492791)) & mask;
        for (;;) {
            const id = table[slot] - 1;
            if (id < 0) {
                q[3 * vertices] = qx;
                q[3 * vertices + 1] = qy;
                q[3 * vertices + 2] = qz;
                table[slot] = vertices + 1;
                vid[i] = vertices++;
                break;
            }
            if (q[3 * id] === qx && q[3 * id + 1] === qy && q[3 * id + 2] === qz) {
                vid[i] = id;
                break;
            }
            slot = (slot + 1) & mask;
        }
    }

    // The faces around each vertex (CSR, in face order).
    const start = new Int32Array(vertices + 1);
    for (let i = 0; i < corners; i++) start[vid[i] + 1]++;
    for (let v = 0; v < vertices; v++) start[v + 1] += start[v];
    const around = new Int32Array(corners);
    const cursor = start.slice(0, vertices);
    for (let i = 0; i < corners; i++) around[cursor[vid[i]]++] = (i / 3) | 0;

    // Corner normals within the crease, shared per (vertex, normal): a vertex's outputs chained.
    const creaseDot = Math.cos((creaseDeg * Math.PI) / 180);
    const outPos = new Float32Array(corners * 3);
    const outNrm = new Float32Array(corners * 3);
    const index = new Uint32Array(corners);
    const head = new Int32Array(vertices).fill(-1);
    const next = new Int32Array(corners);
    let outs = 0;
    for (let i = 0; i < corners; i++) {
        const f3 = 3 * ((i / 3) | 0);
        const nx = fn[f3], ny = fn[f3 + 1], nz = fn[f3 + 2];
        const v = vid[i];
        let sx = 0, sy = 0, sz = 0;
        for (let k = start[v], end = start[v + 1]; k < end; k++) {
            const o = 3 * around[k];
            const ox = fn[o], oy = fn[o + 1], oz = fn[o + 2];
            if (nx * ox + ny * oy + nz * oz > creaseDot) {
                sx += ox;
                sy += oy;
                sz += oz;
            }
        }
        const inv = 1 / (Math.sqrt(sx * sx + sy * sy + sz * sz) || 1);
        const ax = Math.fround(sx * inv), ay = Math.fround(sy * inv), az = Math.fround(sz * inv);
        let out = head[v];
        while (out >= 0 && !(outNrm[3 * out] === ax && outNrm[3 * out + 1] === ay && outNrm[3 * out + 2] === az)) out = next[out];
        if (out < 0) {
            out = outs++;
            outPos[3 * out] = p[3 * i];
            outPos[3 * out + 1] = p[3 * i + 1];
            outPos[3 * out + 2] = p[3 * i + 2];
            outNrm[3 * out] = ax;
            outNrm[3 * out + 1] = ay;
            outNrm[3 * out + 2] = az;
            next[out] = head[v];
            head[v] = out;
        }
        index[i] = out;
    }

    const result = new BufferGeometry();
    result.setAttribute('position', new BufferAttribute(outPos.slice(0, outs * 3), 3));
    result.setAttribute('normal', new BufferAttribute(outNrm.slice(0, outs * 3), 3));
    result.setIndex(new BufferAttribute(index, 1));
    return result;
}
