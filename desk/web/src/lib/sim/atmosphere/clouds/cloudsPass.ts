// takram clouds.vert + clouds.frag in TSL: the quarter-res screen pass (the march itself lives in
// march.ts). Low-res texel t casts its ray through full-res pixel 4t + (this frame's Bayer
// sub-pixel); it writes the clouds' luminance (premultiplied, with aerial perspective to the clouds'
// front) and alpha, (front depth km, velocity) for the temporal resolve, and the light-shaft shadow
// length (km). The march stops at the water plane and at the occluder (terrain) depth when one is
// set; the rest of the scene is left to the composite.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector2, type Texture } from 'three';
import { NodeMaterial } from 'three/webgpu';
import { Fn, If, float, fract, getViewPosition, interleavedGradientNoise, ivec3, length, min, normalize, outputStruct, property, screenCoordinate, texture, uniform, vec2, vec4 } from 'three/tsl';
import { isFarDepth } from '$lib/sim/depthBuffer';
import type { CloudMarch } from './march';

type N = any;

export interface PassUniforms {
    fullResolution: N;
    lowResolution: N;
    jitter: N;
    currentSub: N;
    frame: N;
    inverseProjection: N;
    cameraWorld: N;
    prevViewProjection: N;
    ecefToWorld: N;
    shadowTexel: N;
    /** 0 on the frame after a history reset (preset change, resize): upsample instead. */
    historyValid: N;
    /** 1: the occluder's (terrain's) depth, this frame, stops the march. */
    occluded: N;
    occluderDepth: N;
}

export const createPassUniforms = (occluderDepth: Texture): PassUniforms => ({
    fullResolution: uniform(new Vector2(1, 1)),
    lowResolution: uniform(new Vector2(1, 1)),
    jitter: uniform(new Vector2(0.125, 0.125)),
    currentSub: uniform(new Vector2()),
    frame: uniform(0),
    inverseProjection: uniform(new Matrix4()),
    cameraWorld: uniform(new Matrix4()),
    prevViewProjection: uniform(new Matrix4()),
    ecefToWorld: uniform(new Matrix4()),
    shadowTexel: uniform(1 / 512),
    historyValid: uniform(0),
    occluded: uniform(0),
    occluderDepth: texture(occluderDepth),
});

const clipToUv = (c: N): N => vec2(c.x.div(c.w).mul(0.5).add(0.5), c.y.div(c.w).mul(-0.5).add(0.5));

/** stbn: takram's spatiotemporal blue noise volume (assets.parseSTBN) for the march's start jitter, or
 *  null (gradient noise). */
export function createCloudsMaterial(ctx: N, march: CloudMarch, pu: PassUniforms, stbn: N | null = null): NodeMaterial {
    const colorOut = property('vec4');
    const depthVelocityOut = property('vec4');
    const auxOut = property('vec4');
    const main = Fn(() => {
        // Ray through the full-res pixel this texel stands for this frame.
        const texel: N = screenCoordinate.xy.floor();
        const uvFull: N = texel.mul(4).add(pu.jitter.mul(4)).div(pu.fullResolution).toVar();
        const clip: N = pu.inverseProjection.mul(vec4(uvFull.x.mul(2).sub(1), uvFull.y.mul(-2).add(1), 0.5, 1));
        const worldDir: N = normalize(pu.cameraWorld.mul(vec4(clip.xyz.div(clip.w), 0)).xyz).toVar();
        const rayDirection: N = normalize(ctx.matrixWorldToECEF.mul(vec4(worldDir, 0)).xyz).toVar();
        const cameraPosition: N = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
        // The march's start jitter: takram's spatiotemporal blue noise (assets.stbnTexel: this texel's
        // column, one layer per frame), which averages out spatially and over frames; gradient noise
        // without it (its per-frame shift flickered on thin clouds).
        const jitter = (stbn
            ? stbn.load(ivec3(texel.x.mod(128), texel.y.mod(128), pu.frame.mod(64))).r
            : fract(interleavedGradientNoise(texel.add(0.5)).add(pu.frame.mul(0.618034)))).toVar();
        const pcfPhi = interleavedGradientNoise(texel.add(pu.jitter.mul(37))).mul(Math.PI * 2).toVar();
        // The terrain along this ray (its quarter-res depth, rendered this frame with this camera),
        // and the water plane (y = 0; it spans the view below the horizon): the composite paints the
        // clouds over what lies beyond their front, so they must not be marched behind the water (a
        // camera near cloud height, e.g. a high lake, would cover the boat).
        const sceneDistance = float(1e9).toVar();
        const cameraY: N = pu.cameraWorld.mul(vec4(0, 0, 0, 1)).y;
        If(worldDir.y.lessThan(0).and(cameraY.greaterThan(0)), () => {
            sceneDistance.assign(cameraY.div(worldDir.y.negate()));
        });
        If(pu.occluded.greaterThan(0.5), () => {
            const d: N = pu.occluderDepth.sample(uvFull).level(float(0)).x;
            If(isFarDepth(d).not(), () => {
                sceneDistance.assign(min(sceneDistance, length(getViewPosition(uvFull, d, pu.inverseProjection))));
            });
        });
        const r = march({ rayDirection, cameraPosition, jitter, pcfPhi, sceneDistance });

        const depthVelocity = vec4(0).toVar();
        If(r.frontDepth.greaterThanEqual(0), () => {
            const frontPosition = rayDirection.mul(r.frontDepth).add(cameraPosition);
            const frontWorld: N = pu.ecefToWorld.mul(vec4(frontPosition.sub(ctx.altitudeCorrectionECEF), 1)).xyz;
            depthVelocity.assign(vec4(r.frontDepth.div(1000), uvFull.sub(clipToUv(pu.prevViewProjection.mul(vec4(frontWorld, 1)))), 0));
        }).Else(() => {
            // No clouds: reproject the direction (at infinity).
            depthVelocity.assign(vec4(1e4, uvFull.sub(clipToUv(pu.prevViewProjection.mul(vec4(worldDir, 0)))), 0));
        });
        colorOut.assign(r.color);
        depthVelocityOut.assign(depthVelocity);
        auxOut.assign(vec4(r.shadowLength.div(1000), 0, 0, 1));   // km: fits half float
        return r.color;
    });
    const material = new NodeMaterial();
    material.colorNode = main();
    material.outputNode = outputStruct(colorOut, depthVelocityOut, auxOut);
    material.name = 'TakramClouds';
    return material;
}
