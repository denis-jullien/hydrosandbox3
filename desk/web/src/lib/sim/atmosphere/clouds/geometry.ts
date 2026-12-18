// Small TSL helpers from takram's core shaders (math, raySphereIntersection) and clouds.glsl.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { If, abs, dot, float, length, max, normalize, saturate, select, sqrt, vec2 } from 'three/tsl';

type N = any;
const nd = (v: N): N => (typeof v === 'number' ? float(v) : v);

export const remapClamped = (x: N, a: N, b: N): N => saturate(nd(x).sub(a).div(nd(b).sub(a)));

/** Ray (origin o, unit direction d) vs sphere of radius r at the origin: distances, −1 if missed.
 *  |o|² − r² is computed as (|o| − r)(|o| + r): ECEF metres squared lose float precision. */
export function raySphere(o: N, d: N, r: N): { near: N; far: N } {
    const b = dot(o, d).toVar();
    const lo = length(o);
    const c = lo.sub(r).mul(lo.add(r));
    const disc = b.mul(b).sub(c).toVar();
    const s = sqrt(max(disc, 0));
    const hit = disc.greaterThanEqual(0);
    return { near: select(hit, b.negate().sub(s), float(-1)), far: select(hit, b.negate().add(s), float(-1)) };
}

/** takram rayIntersectsGround: the ray points down and passes within the bottom sphere. */
export function rayIntersectsGround(o: N, d: N, bottomRadius: N): N {
    const r = length(o);
    const mu = dot(o, d).div(r);
    return mu.lessThan(0).and(r.mul(sqrt(max(float(1).sub(mu.mul(mu)), 0))).lessThanEqual(bottomRadius));
}

/** takram getCubeSphereUv (mirrored by globeUv.ts). */
export function cubeSphereUv(position: N): N {
    const n: N = normalize(position).toVar();
    const f: N = abs(n).toVar();
    const m: N = vec2(0).toVar();
    If(f.y.greaterThan(f.x).and(f.y.greaterThan(f.z)), () => {
        m.assign(select(n.y.greaterThan(0), vec2(n.x.negate(), n.z), n.xz));
    }).ElseIf(f.x.greaterThan(f.y).and(f.x.greaterThan(f.z)), () => {
        m.assign(select(n.x.greaterThan(0), n.yz, vec2(n.y.negate(), n.z)));
    }).Else(() => {
        m.assign(select(n.z.greaterThan(0), n.xy, vec2(n.x, n.y.negate())));
    });
    const m2: N = m.mul(m).toVar();
    const q = dot(m2, vec2(-2, 2)).sub(3).toVar();
    const inner = sqrt(max(m2.x.mul(-24).add(q.mul(q)), 0));
    const ux: N = sqrt(max(float(1.5).add(m2.x).sub(m2.y).sub(inner.mul(0.5)), 0)).mul(select(m.x.greaterThan(0), float(1), float(-1))).toVar();
    const uy: N = sqrt(float(6).div(float(3).sub(ux.mul(ux)))).mul(m.y);
    return vec2(ux, uy).mul(0.5).add(0.5);
}
