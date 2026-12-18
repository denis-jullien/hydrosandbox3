// takram clouds.frag's march in TSL, as a function emitting nodes inline (call inside a Fn): the
// primary march with secondary marches to the sun / ground, beer-shadow-map self-shadowing, takram's
// light shafts (shadow length; when the quality asks) and the aerial perspective to the clouds'
// front, stopping at the opaque scene (terrain) when given. Used by the quarter-res screen pass and by
// the environment cube.
/* eslint-disable @typescript-eslint/no-explicit-any */
import {
    Break, Continue, If, Loop, abs, any, dot, exp, float, length, log2, max, min, mix, normalize, select, vec2, vec3, vec4,
} from 'three/tsl';
import { getIndirectLuminanceToPoint, getSplitIlluminance, getSplitScalarIlluminance } from '@takram/three-atmosphere/webgpu';
import type { CloudsQuality } from './quality';
import { cloudsUniforms, insideLayerIntervals, type Media } from './media';
import { cubeSphereUv, rayIntersectsGround, raySphere, remapClamped } from './geometry';
import { multipleScattering, octavePhases } from './scattering';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;
const MAX_SHADOW_FILTER_RADIUS = 6;

export type ShadowSampler = (position: N, distanceOffset: N, radius: N, phi: N, bottomRadius: N) => N;
/** sceneDistance (m): the opaque scene along the ray (the terrain); the march stops there. */
export interface CloudRay { rayDirection: N; cameraPosition: N; jitter: N; pcfPhi: N; sceneDistance?: N }
export interface CloudMarchResult { color: N; frontDepth: N; shadowLength: N }

export function createCloudMarch(ctx: N, media: Media, shadow: ShadowSampler, q: CloudsQuality) {
    const u = cloudsUniforms;
    return ({ rayDirection, cameraPosition, jitter, pcfPhi, sceneDistance }: CloudRay): CloudMarchResult => {
        const P = ctx.parametersNode;
        const worldToUnit = P.worldToUnit;
        const bottomRadius = P.bottomRadius.div(worldToUnit).toVar();
        const sunDirection = ctx.sunDirectionECEF;
        const cameraHeight = ctx.cameraHeight;
        const cosTheta = dot(sunDirection, rayDirection).toVar();
        const phases = octavePhases(cosTheta, q.multiScatteringOctaves);

        // Sun and sky light: interpolated between the layers' bottom and top above the camera
        // (takram's vertex-stage approximation), or per sample on High. Ground light at the camera.
        const surfaceN = normalize(cameraPosition);
        const lMin = getSplitScalarIlluminance(surfaceN.mul(bottomRadius.add(u.minHeight)).mul(worldToUnit), sunDirection).toConst();
        const lMax = getSplitScalarIlluminance(surfaceN.mul(bottomRadius.add(u.maxHeight)).mul(worldToUnit), sunDirection).toConst();
        const lGround = getSplitScalarIlluminance(cameraPosition.mul(worldToUnit), sunDirection).toConst();
        const minSun = lMin.get('direct').toVar();
        const minSky = lMin.get('indirect').toVar();
        const maxSun = lMax.get('direct').toVar();
        const maxSky = lMax.get('indirect').toVar();
        const groundSun = lGround.get('direct').toVar();
        const groundSky = lGround.get('indirect').toVar();
        const sunSky = (position: N, height: N): { sun: N; sky: N } => {
            if (q.accurateSunSkyLight) {
                const l = getSplitScalarIlluminance(position.mul(worldToUnit), sunDirection).toConst();
                return { sun: l.get('direct'), sky: l.get('indirect') };
            }
            const a = remapClamped(height, u.minHeight, u.maxHeight);
            return { sun: mix(minSun, maxSun, a), sky: mix(minSky, maxSky, a) };
        };
        // Ground irradiance under a sample: per point on High (takram ACCURATE_SUN_SKY_LIGHT).
        const groundLight = (position: N, normal: N, height: N): { sun: N; sky: N } => {
            if (q.accurateSunSkyLight) {
                const l = getSplitIlluminance(position.sub(normal.mul(height)).mul(worldToUnit), normal, sunDirection).toConst();
                return { sun: l.get('direct'), sky: l.get('indirect') };
            }
            return { sun: groundSun, sky: groundSky };
        };

        // Secondary march (to the sun / to the ground): optical depth over growing steps.
        const marchOpticalDepth = (origin: N, dir: N, maxIter: number, mipLevel: N): { opticalDepth: N; rayDistance: N } => {
            const opticalDepth = float(0.5).toVar();   // takram's fudge when no step is taken
            const rayDistance = float(0).toVar();
            if (maxIter === 0) return { opticalDepth, rayDistance };
            const count = max(float(maxIter + 1).sub(mipLevel.mul(maxIter)).sub(jitter), 0).floor().toVar();
            If(count.greaterThanEqual(1), () => {
                opticalDepth.assign(0);
                const step = float(q.minSecondaryStepSize).div(count).toVar();
                const next = step.mul(jitter).toVar();
                Loop(maxIter, ({ i }: { i: N }) => {
                    If(float(i).greaterThanEqual(count), () => {
                        Break();
                    });
                    rayDistance.assign(next);
                    const position = dir.mul(next).add(origin).toVar();
                    const uv = cubeSphereUv(position).toVar();
                    const w = media.sampleWeather(uv, length(position).sub(bottomRadius), mipLevel);
                    const m = media.sampleMedia(w, position, uv, mipLevel, jitter);
                    opticalDepth.addAssign(m.extinction.mul(step));
                    next.addAssign(step);
                    step.mulAssign(q.secondaryStepScale);
                });
            });
            return { opticalDepth, rayDistance };
        };

        // Ray segment through the cloud layers (takram getRayNearFar).
        const ground = rayIntersectsGround(cameraPosition, rayDirection, bottomRadius).toVar();
        const sMin = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.minHeight));
        const sMax = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.maxHeight));
        const rayNear = float(-1).toVar();
        const rayFar = float(-1).toVar();
        If(cameraHeight.lessThan(u.minHeight), () => {
            If(ground.not(), () => {
                rayNear.assign(sMin.far);
                rayFar.assign(min(sMax.far, q.maxRayDistance));
            });
        }).ElseIf(cameraHeight.lessThan(u.maxHeight), () => {
            rayNear.assign(0);
            rayFar.assign(select(ground, sMin.near, sMax.far));
        }).Else(() => {
            rayNear.assign(sMax.near);
            rayFar.assign(select(ground, sMin.near, sMax.far));
        });
        if (sceneDistance) rayFar.assign(min(rayFar, sceneDistance));

        const color = vec4(0).toVar();
        const frontDepth: N = float(-1).toVar();
        If(rayNear.greaterThanEqual(0).and(rayFar.greaterThan(rayNear)), () => {
            const rayOrigin = rayDirection.mul(rayNear).add(cameraPosition).toVar();
            const maxRayDistance = rayFar.sub(rayNear).toVar();
            const stepSize = float(q.minStepSize).add(rayNear.mul(q.perspectiveStepScale - 1)).toVar();
            const rayDistance = stepSize.mul(jitter).mul(2).toVar();
            const radiance = vec3(0).toVar();
            const transmittance = float(1).toVar();
            const weightedDistanceSum = float(0).toVar();
            const transmittanceSum = float(0).toVar();
            Loop(q.maxIterationCount, () => {
                If(rayDistance.greaterThan(maxRayDistance), () => {
                    Break();
                });
                const position = rayDirection.mul(rayDistance).add(rayOrigin).toVar();
                const height: N = length(position).sub(bottomRadius).toVar();
                const mipLevel: N = log2(max(float(1), rayDistance.mul(1e-5).add(1))).toVar();
                If(insideLayerIntervals(height), () => {
                    stepSize.mulAssign(q.perspectiveStepScale);
                    rayDistance.addAssign(mix(stepSize, q.maxStepSize, min(mipLevel, 1)));
                    Continue();
                });
                const uv = cubeSphereUv(position).toVar();
                const w = media.sampleWeather(uv, height, mipLevel);
                If(any(w.density.greaterThan(vec4(q.minDensity))).not(), () => {
                    // Longer steps through empty space.
                    stepSize.mulAssign(q.perspectiveStepScale);
                    rayDistance.addAssign(mix(stepSize, q.maxStepSize, min(mipLevel, 1)));
                    Continue();
                });
                const m = media.sampleMedia(w, position, uv, mipLevel, jitter);
                If(m.extinction.greaterThan(q.minExtinction), () => {
                    const light = sunSky(position, height);
                    const surfaceNormal = normalize(position).toVar();
                    const toSun = marchOpticalDepth(position, sunDirection, q.maxIterationCountToSun, mipLevel);
                    const opticalDepth = toSun.opticalDepth.toVar();
                    If(height.lessThan(u.shadowTopHeight), () => {
                        // Beer shadow map beyond the marched distance; PCF only with the sun low.
                        const radius = remapClamped(dot(sunDirection, surfaceNormal), float(0.1), float(0)).mul(MAX_SHADOW_FILTER_RADIUS);
                        opticalDepth.addAssign(shadow(position, toSun.rayDistance, radius, pcfPhi, bottomRadius));
                    });
                    const L = light.sun.mul(multipleScattering(opticalDepth, phases)).toVar();
                    if (q.maxIterationCountToGround > 0) {
                        If(height.lessThan(u.shadowTopHeight).and(mipLevel.lessThan(0.5)), () => {
                            const toGround = marchOpticalDepth(position, surfaceNormal.negate(), q.maxIterationCountToGround, mipLevel);
                            const g = groundLight(position, surfaceNormal, height);
                            const groundIrradiance = g.sky.add(g.sun.mul(float(1).sub(u.coverage)));
                            const bounced = groundIrradiance.mul(0.3 / Math.PI).mul(exp(toGround.opticalDepth.negate()));
                            L.addAssign(bounced.mul(RECIPROCAL_PI4).mul(u.groundBounceScale));
                        });
                    }
                    // Crude sky gradient: better than none in the shadows.
                    const skyGradient = dot(w.heightFraction.mul(0.5).add(0.5), m.weight);
                    L.addAssign(light.sky.mul(RECIPROCAL_PI4).mul(skyGradient).mul(u.skyLightScale));
                    L.mulAssign(m.scattering);
                    L.mulAssign(float(1).sub(u.powderScale.mul(exp(m.extinction.mul(u.powderExponent).negate()))));
                    // Energy-conserving integration (Frostbite 2016, 5.6.3).
                    const t = exp(m.extinction.mul(stepSize).negate()).toVar();
                    radiance.addAssign(transmittance.mul(L.sub(L.mul(t)).div(max(m.extinction, 1e-7))));
                    transmittance.mulAssign(t);
                    // Aerial-perspective front (Frostbite 2016, 5.9.1).
                    weightedDistanceSum.addAssign(rayDistance.mul(transmittance));
                    transmittanceSum.addAssign(transmittance);
                });
                If(transmittance.lessThanEqual(q.minTransmittance), () => {
                    Break();
                });
                stepSize.mulAssign(q.perspectiveStepScale);
                rayDistance.addAssign(stepSize);
            });
            color.assign(vec4(radiance, remapClamped(transmittance, float(1), float(q.minTransmittance))));
            If(transmittanceSum.greaterThan(0), () => {
                frontDepth.assign(rayNear.add(weightedDistanceSum.div(transmittanceSum)));
            });
        });

        // Light shafts (takram getShadowRayNearFar + marchShadowLength), before the aerial perspective.
        const shadowLength: N = float(0).toVar();
        if (q.lightShafts) {
            If(u.shadowTopHeight.greaterThan(0), () => {
                const sTop = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.shadowTopHeight));
                const sGround = raySphere(cameraPosition, rayDirection, bottomRadius);
                const shNear = select(cameraHeight.lessThan(u.shadowTopHeight), float(0), sTop.near).toVar();
                const shFar = min(select(ground, sGround.near, sTop.far), q.maxShadowLengthRayDistance).toVar();
                if (sceneDistance) shFar.assign(min(shFar, sceneDistance));
                If(frontDepth.greaterThanEqual(0), () => {
                    shFar.assign(mix(shFar, min(frontDepth, shFar), color.a));   // clamp at the clouds, by alpha
                });
                If(shNear.greaterThanEqual(0).and(shFar.greaterThan(shNear)), () => {
                    const origin = rayDirection.mul(shNear).add(cameraPosition).toVar();
                    const maxDistance = shFar.sub(shNear).toVar();
                    const step = float(q.minShadowLengthStepSize).toVar();
                    const distance = step.mul(jitter).toVar();
                    Loop(q.maxShadowLengthIterationCount, () => {
                        If(distance.greaterThan(maxDistance), () => {
                            Break();
                        });
                        const od = shadow(rayDirection.mul(distance).add(origin), float(0), float(0), pcfPhi, bottomRadius);
                        shadowLength.addAssign(float(1).sub(exp(od.negate())).mul(step));
                        step.mulAssign(q.perspectiveStepScale);
                        distance.addAssign(step);
                    });
                });
            });
        }

        // Keep it finite (|x| < 1e20 is false for NaN / Inf with ordered comparisons, as
        // Tint emits on Vulkan; WGSL lets fast-math backends assume no NaN): a bad value would spread through the
        // temporal history (black sky patches were seen once, not reproduced).
        shadowLength.assign(select((abs(shadowLength) as N).lessThan(1e20), max(shadowLength, 0), float(0)));
        If(frontDepth.greaterThanEqual(0), () => {
            const frontPosition = rayDirection.mul(frontDepth).add(cameraPosition).toVar();
            const ap = getIndirectLuminanceToPoint(
                cameraPosition.mul(worldToUnit), frontPosition.mul(worldToUnit), vec2(shadowLength.mul(worldToUnit) as N, 0), sunDirection,
            ).toConst();
            // takram's ray-marched radiance-to-point returns invalid values for some fronts (a
            // weighted depth between a near cumulus edge and far cirrus drew black outlines):
            // keep finite, transmittance in [0, 1], inscatter ≥ 0 (finite: |x| < 1e20, false for NaN).
            const finite = (x: N, fallback: number): N => select((abs(x) as N).lessThan(vec3(1e20)), x, vec3(fallback));
            const apT = finite(ap.get('transmittance'), 1).clamp(0, 1);
            const apL = max(finite(ap.get('luminance'), 0), vec3(0));
            color.assign(vec4(color.rgb.mul(apT).add(apL.mul(color.a)), color.a));
        });
        return { color, frontDepth, shadowLength };
    };
}

export type CloudMarch = ReturnType<typeof createCloudMarch>;
