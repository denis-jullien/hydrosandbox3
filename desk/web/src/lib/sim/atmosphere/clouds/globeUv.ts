// takram clouds' getCubeSphereUv (clouds.glsl) in JS, mirrored exactly by the TSL version in
// geometry.ts: the weather texture's UV on the globe. Used to move the weather with the wind.

export function cubeSphereUv(x: number, y: number, z: number): [number, number] {
    const len = Math.hypot(x, y, z);
    const n = [x / len, y / len, z / len];
    const f = n.map(Math.abs);
    let m: [number, number];
    if (f[1] > f[0] && f[1] > f[2]) m = n[1] > 0 ? [-n[0], n[2]] : [n[0], n[2]];
    else if (f[0] > f[1] && f[0] > f[2]) m = n[0] > 0 ? [n[1], n[2]] : [-n[1], n[2]];
    else m = n[2] > 0 ? [n[0], n[1]] : [n[0], -n[1]];
    const m2x = m[0] * m[0];
    const m2y = m[1] * m[1];
    const q = -2 * m2x + 2 * m2y - 3;
    const ux = Math.sqrt(Math.max(0, 1.5 + m2x - m2y - 0.5 * Math.sqrt(Math.max(0, -24 * m2x + q * q)))) * (m[0] > 0 ? 1 : -1);
    const uy = Math.sqrt(6 / (3 - ux * ux)) * m[1];
    return [ux * 0.5 + 0.5, uy * 0.5 + 0.5];
}

type V = { x: number; y: number; z: number };

/** Weather-UV change of a point p (ECEF) carried by velocity v (m/s, ECEF) over dt seconds. */
export function weatherUvDelta(p: V, v: V, dt: number): [number, number] {
    if (v.x === 0 && v.y === 0 && v.z === 0) return [0, 0];
    // Central difference over a 1 m displacement, scaled: linear in dt, no float cancellation.
    const len = Math.hypot(v.x, v.y, v.z);
    const d = { x: v.x / len, y: v.y / len, z: v.z / len };
    const [u1, v1] = cubeSphereUv(p.x + d.x, p.y + d.y, p.z + d.z);
    const [u0, v0] = cubeSphereUv(p.x - d.x, p.y - d.y, p.z - d.z);
    const k = (len * dt) / 2;
    return [(u1 - u0) * k, (v1 - v0) * k];
}
