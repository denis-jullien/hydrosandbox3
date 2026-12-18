// The clouds over the scene, built on the takram side: clouds over the pixels beyond their front
// (takram cloudsEffect: colour · (1 − a) + clouds; the sky, and the terrain the march stopped at), then
// takram's analytic haze (clouds.frag approximateHaze) over every pixel — to the scene distance from
// this frame's depth, or over the sky to the cloud top, clamped at the clouds' resolved front — and
// the resolved shadow length as the aerial perspective's input.
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { Texture } from 'three';
import { Fn, If, abs, dot, exp, float, getViewPosition, length, max, min, mix, normalize, saturate, screenUV, select, texture, vec2, vec3, vec4 } from 'three/tsl';
import { getSplitScalarIlluminance } from '@takram/three-atmosphere/webgpu';
import { isFarDepth } from '$lib/sim/depthBuffer';
import { cloudsUniforms } from './media';
import { rayIntersectsGround, raySphere, remapClamped } from './geometry';
import { phaseFunction } from './scattering';
import type { PassUniforms } from './cloudsPass';
import type { HistoryNodes } from './history';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;

/** (shadow length, 0) in the atmosphere's units: shadowed segment starting at the camera. */
export function shadowLengthNode(ctx: N, history: HistoryNodes): N {
    return vec2(history.aux.sample(screenUV).x.mul(1000).mul(ctx.parametersNode.worldToUnit) as N, 0);
}

export function createComposite(ctx: N, pu: PassUniforms, history: HistoryNodes) {
    const u = cloudsUniforms;
    return (color: N, sceneDepth: Texture): N => Fn(() => {
        const P = ctx.parametersNode;
        const worldToUnit = P.worldToUnit;
        const bottomRadius = P.bottomRadius.div(worldToUnit).toVar();
        const sunDirection = ctx.sunDirectionECEF;
        const uv = screenUV;
        // Explicit LOD: first used inside If(sky) (non-uniform control flow).
        const clouds = history.color.sample(uv).level(float(0));
        const aux = history.aux.sample(uv).level(float(0));
        const depth = texture(sceneDepth, uv).r.toVar();
        const sky = isFarDepth(depth).toVar();
        // Scene distance (m): infinite over the sky. The clouds cover what lies beyond their front
        // (the sky, far terrain — the march stopped at the terrain), never the vessel or near water.
        const sceneDistance = float(1e20).toVar();
        If(sky.not(), () => {
            sceneDistance.assign(length(getViewPosition(uv, depth, pu.inverseProjection)));
        });
        const front = aux.y.mul(1000);
        const c = color.toVar();
        const col = vec3(c.rgb).toVar();
        If(front.lessThan(sceneDistance), () => {
            col.assign(c.rgb.mul(clouds.a.oneMinus()).add(clouds.rgb));
        });

        // Haze.
        const clip: N = pu.inverseProjection.mul(vec4(uv.x.mul(2).sub(1), uv.y.mul(-2).add(1), 0.5, 1));
        const worldDir: N = normalize(pu.cameraWorld.mul(vec4(clip.xyz.div(clip.w), 0)).xyz);
        const rayDirection: N = normalize(ctx.matrixWorldToECEF.mul(vec4(worldDir, 0)).xyz).toVar();
        const cameraPosition: N = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
        const far = float(0).toVar();
        If(sky, () => {
            const ground = rayIntersectsGround(cameraPosition, rayDirection, bottomRadius);
            const top = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.maxHeight)).far;
            const toGround = raySphere(cameraPosition, rayDirection, bottomRadius).near;
            far.assign(select(ground, toGround, top));
        }).Else(() => {
            far.assign(sceneDistance);
        });
        If(front.lessThan(far), () => {
            far.assign(mix(far, front, clouds.a));   // clamp at the clouds' front
        });
        far.assign(select((abs(far) as N).lessThan(1e20), far, float(0)));   // finite (NaN / Inf → no haze)
        const l = getSplitScalarIlluminance(cameraPosition.mul(worldToUnit), sunDirection).toConst();
        const cameraHeight = ctx.cameraHeight;
        const modulation = remapClamped(u.coverage, float(0.2), float(0.4));
        const density = modulation.mul(u.hazeDensityScale).mul(exp(cameraHeight.mul(u.hazeExponent).negate()));
        // Blend the normal at the origin and at the horizon by their angle (takram).
        const nOrigin = normalize(cameraPosition);
        const nHorizon = cameraPosition.sub(rayDirection.mul(dot(cameraPosition, rayDirection))).div(bottomRadius);
        const normal = mix(nOrigin, nHorizon, remapClamped(dot(nOrigin, nHorizon), float(0.9), float(1)));
        const angle = max(dot(normal, rayDirection), 1e-5);
        const exponent = angle.mul(u.hazeExponent);
        const linearTerm = density.div(u.hazeExponent).div(angle);
        const expTerm = float(1).sub(exp(max(far, 0).mul(exponent).negate()));
        const shadowExpTerm = float(1).sub(exp(min(max(far, 0), aux.x.mul(1000)).mul(exponent).negate()));
        const opacity = saturate(float(1).sub(exp(expTerm.mul(linearTerm).negate())));
        const shadowOpacity = saturate(float(1).sub(exp(max(expTerm.sub(shadowExpTerm).mul(linearTerm), 0).negate())));
        const inscatter = l.get('direct').mul(phaseFunction(dot(sunDirection, rayDirection))).mul(shadowOpacity)
            .add(l.get('indirect').mul(RECIPROCAL_PI4).mul(u.skyLightScale).mul(opacity))
            .mul(u.hazeScatteringCoefficient.div(u.hazeAbsorptionCoefficient.add(u.hazeScatteringCoefficient)));
        col.assign(mix(col, inscatter, opacity));
        return vec4(col, c.a);
    })();
}
