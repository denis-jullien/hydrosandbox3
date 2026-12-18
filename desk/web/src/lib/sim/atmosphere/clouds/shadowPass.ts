// takram shadow.frag in TSL: one beer-shadow-map cascade. Each texel marches the clouds from above
// the cloud tops towards −sun and stores (front depth km, mean extinction, max optical depth, tail).
// No temporal pass and no jitter (fixed steps are temporally stable; the spec's decision).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector3 } from 'three';
import { NodeMaterial } from 'three/webgpu';
import { Break, Continue, Fn, If, Loop, any, clamp, cos, dot, exp, float, length, max, min, mix, screenUV, select, sin, smoothstep, uniform, vec2, vec4 } from 'three/tsl';
import type { CloudsQuality } from './quality';
import { cloudsUniforms, insideLayerIntervals, type Media } from './media';
import { cubeSphereUv, raySphere } from './geometry';

type N = any;

export interface CascadeUniforms { centre: N; right: N; up: N; halfExtent: N; rayStart: N; sunWorld: N }

export const createCascadeUniforms = (): CascadeUniforms => ({
    centre: uniform(new Vector3()),
    right: uniform(new Vector3(1, 0, 0)),
    up: uniform(new Vector3(0, 0, -1)),
    halfExtent: uniform(6000),
    rayStart: uniform(1e4),
    sunWorld: uniform(new Vector3(0, 1, 0)),
});

const OPTICAL_DEPTH_TAIL_SCALE = 2;

export function createShadowMaterial(ctx: N, media: Media, q: CloudsQuality['shadow'], c: CascadeUniforms, mipLevel: number): NodeMaterial {
    const u = cloudsUniforms;
    const main = Fn(() => {
        const P = ctx.parametersNode;
        const bottomRadius = P.bottomRadius.div(P.worldToUnit).toVar();
        const st = screenUV;
        const pWorld = c.centre
            .add(c.right.mul(st.x.sub(0.5).mul(2).mul(c.halfExtent)))
            .add(c.up.mul(st.y.sub(0.5).mul(2).mul(c.halfExtent)))
            .add(c.sunWorld.mul(c.rayStart));
        const origin = ctx.matrixWorldToECEF.mul(vec4(pWorld, 1)).xyz.add(ctx.altitudeCorrectionECEF).toVar();
        const dir = ctx.sunDirectionECEF.negate().toVar();
        const top = raySphere(origin, dir, bottomRadius.add(u.shadowTopHeight)).near;
        const bottom = raySphere(origin, dir, bottomRadius.add(u.shadowBottomHeight)).near;
        const rayNear = max(top, 0).toVar();
        const rayFar = select(bottom.lessThan(0), float(1e6), bottom).toVar();
        const rayOrigin = dir.mul(rayNear).add(origin).toVar();
        const maxRayDistance = max(rayFar.sub(rayNear), 0).toVar();
        const stepSize = clamp(maxRayDistance.div(q.maxIterationCount), q.minStepSize, q.maxStepSize).toVar();
        const rayDistance = stepSize.mul(0.5).toVar();
        const extinctionSum = float(0).toVar();
        const maxOpticalDepth = float(0).toVar();
        const tail = float(0).toVar();
        const transmittance = float(1).toVar();
        const weightedDistanceSum = float(0).toVar();
        const transmittanceSum = float(0).toVar();
        const count = float(0).toVar();
        const mip = float(mipLevel);
        Loop(q.maxIterationCount, () => {
            If(rayDistance.greaterThan(maxRayDistance), () => {
                Break();
            });
            const position = dir.mul(rayDistance).add(rayOrigin).toVar();
            const height = length(position).sub(bottomRadius).toVar();
            If(insideLayerIntervals(height), () => {
                rayDistance.addAssign(stepSize);
                Continue();
            });
            const uv = cubeSphereUv(position).toVar();
            const w = media.sampleWeather(uv, height, mip);
            If(any(w.density.greaterThan(vec4(q.minDensity))), () => {
                const m = media.sampleMedia(w, position, uv, mip, float(0.5));
                If(m.extinction.greaterThan(q.minExtinction), () => {
                    extinctionSum.addAssign(m.extinction);
                    maxOpticalDepth.addAssign(m.extinction.mul(stepSize));
                    transmittance.mulAssign(exp(m.extinction.mul(stepSize).negate()));
                    weightedDistanceSum.addAssign(rayDistance.mul(transmittance));
                    transmittanceSum.addAssign(transmittance);
                    count.addAssign(1);
                });
            });
            If(transmittance.lessThanEqual(q.minTransmittance), () => {
                // Most optical depth sits beyond the minimum-transmittance point (takram's tail).
                tail.assign(min(stepSize.mul(OPTICAL_DEPTH_TAIL_SCALE).mul(exp(float(1).sub(count))), stepSize.mul(0.5)));
                Break();
            });
            rayDistance.addAssign(stepSize);
        });
        const frontDepth = min(weightedDistanceSum.div(max(transmittanceSum, 1e-7)), maxRayDistance);
        return select(
            count.greaterThan(0),
            vec4(frontDepth.div(1000), extinctionSum.div(max(count, 1)), maxOpticalDepth, tail),
            vec4(maxRayDistance.div(1000), 0, 0, 0),
        );
    });
    const material = new NodeMaterial();
    // fragmentNode, not colorNode: opaque materials force colorNode's alpha to 1 (NodeMaterial
    // setupDiffuseColor), and the alpha channel carries data here.
    material.fragmentNode = main();
    material.name = 'TakramCloudsShadow';
    return material;
}

/** takram readShadowOpticalDepth / sampleShadowOpticalDepth over two fixed cascades (near, far). */
export function createShadowSampler(ctx: N, near: { map: N; c: CascadeUniforms }, far: { map: N; c: CascadeUniforms }, ecefToWorld: N, texelSize: N, pcfSamples: number) {
    const u = cloudsUniforms;
    const cascadeUv = (world: N, c: CascadeUniforms): N => {
        const d = world.sub(c.centre);
        return vec2(dot(d, c.right), dot(d, c.up)).div(c.halfExtent.mul(2)).add(0.5);
    };
    const read = (map: N, st: N, toTop: N, offset: N): N => {
        const s = map.sample(st).level(0);
        const toFront = max(toTop.sub(offset).sub(s.r.mul(1000)), 0);
        return min(s.b.add(s.a), s.g.mul(toFront));
    };
    const readPcf = (map: N, st: N, toTop: N, offset: N, radius: N, phi: N): N => {
        if (pcfSamples <= 1) return read(map, st, toTop, offset);
        const out = float(0).toVar();
        If(radius.lessThan(0.1), () => {
            out.assign(read(map, st, toTop, offset));
        }).Else(() => {
            let sum: N = float(0);
            for (let i = 0; i < pcfSamples; i++) {
                // Vogel disk.
                const r = Math.sqrt((i + 0.5) / pcfSamples);
                const theta = phi.add(i * 2.399963229728653);
                const o = vec2(cos(theta), sin(theta)).mul(r).mul(radius).mul(texelSize);
                sum = sum.add(read(map, st.add(o), toTop, offset));
            }
            out.assign(sum.div(pcfSamples));
        });
        return out;
    };
    const edge = (st: N): N => min(min(st.x, st.y), min(float(1).sub(st.x), float(1).sub(st.y)));
    return (position: N, distanceOffset: N, radius: N, phi: N, bottomRadius: N): N => {
        const od = float(0).toVar();
        const toTop = raySphere(position, ctx.sunDirectionECEF, bottomRadius.add(u.shadowTopHeight)).far.toVar();
        If(toTop.greaterThan(0), () => {
            const world = ecefToWorld.mul(vec4(position.sub(ctx.altitudeCorrectionECEF), 1)).xyz.toVar();
            const stN = cascadeUv(world, near.c).toVar();
            const stF = cascadeUv(world, far.c).toVar();
            const eN = edge(stN).toVar();
            const eF = edge(stF).toVar();
            // Near more than 10 % of the map width from every edge, blended into far over that band;
            // far fades out over its own 10 % edge band.
            If(eN.greaterThan(0.1), () => {
                od.assign(readPcf(near.map, stN, toTop, distanceOffset, radius, phi));
            }).ElseIf(eF.greaterThan(0), () => {
                const f = readPcf(far.map, stF, toTop, distanceOffset, radius, phi).mul(smoothstep(float(0), float(0.1), eF)).toVar();
                If(eN.greaterThan(0), () => {
                    od.assign(mix(f, readPcf(near.map, stN, toTop, distanceOffset, radius, phi), eN.div(0.1)));
                }).Else(() => {
                    od.assign(f);
                });
            });
        });
        return od;
    };
}
