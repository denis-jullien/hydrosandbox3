// The underwater view in the post chain (spec §1, §3): the lens test per pixel at the near plane (the sea
// height there — the waves' plane at the camera and the wake's heights — against the point's height),
// and the fog for underwater pixels (Beer–Lambert with a fraction of the water type's σ, the body
// colour in-scattered, a ray leaving the water fogged only to the surface). Skipped while inactive.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Fn, If, abs, exp, float, getViewPosition, length, max, min, normalize, screenUV, select, smoothstep, vec2, vec3, vec4 } from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { bandSample, optics, wakeBands } from '$lib/sim/effects/waterHooks';
import { REVERSED_DEPTH, isFarDepth } from '$lib/sim/depthBuffer';
import { SUNK_TOLERANCE_M, SUNK_TOLERANCE_PER_M, UNDERWATER_SIGMA_SCALE } from './optics';
import { underwater } from './hooks';

/** The water's height terms at world xz, as the water's vertices add them: the waves, both wake bands
 *  (η in .x) and the exact-surface factor (X: 0 removes the wake heights). */
export function surfaceHeightParts(xz: any): { waves: any; broad: any; strut: any; factor: any } {
    return {
        waves: waveSurface(xz),
        broad: bandSample(wakeBands.broad, xz.sub(wakeBands.broad.origin)),
        strut: bandSample(wakeBands.strut, xz.sub(wakeBands.strut.origin)),
        factor: wakeBands.height,
    };
}

/** The water's height at world xz: the waves plus both wake bands' heights × the exact-surface factor. */
export function surfaceHeightNode(xz: any): any {
    const p = surfaceHeightParts(xz);
    return p.waves.x.add(p.broad.x.add(p.strut.x).mul(p.factor));
}

/** The scene camera as uniforms (RenderPipeline copies them each frame): in a post-processing pass three's
 *  camera nodes are the pass's own orthographic quad camera. */
export interface SceneCamera { projInv: any; world: any; position: any }

/** The near-plane point at screen uv (default: the pixel's), in world space. */
const nearPoint = (cam: SceneCamera, uv: any = screenUV): any => {
    const ndc = vec4(uv.x.mul(2).sub(1), uv.y.oneMinus().mul(2).sub(1), float(REVERSED_DEPTH ? 1 : 0), 1);
    const v: any = cam.projInv.mul(ndc);
    return cam.world.mul(vec4(v.xyz.div(v.w), 1)).xyz;
};

/** The wake bands' height at world xz (× the exact-surface factor). */
const wakeHeight = (xz: any): any => { const p = surfaceHeightParts(xz); return p.broad.x.add(p.strut.x).mul(p.factor); };
const WAKE_SLOPE_DX = 0.05;                     // the wake's slope at the camera: central differences over 10 cm

/** The sea's height near the camera, for the lens test: a plane through the camera's point — the waves'
 *  height and slope there (from the CPU) and the wake's (its texture read at the camera and 5 cm around).
 *  The near plane is ~10 cm across, the sea flat over it; read per pixel, the wake's coarse texels made
 *  the waterline step. A plane cuts the near plane in a straight line. */
export function lensSurfaceNode(xz: any, cam: SceneCamera): any {
    const c = cam.position.xz;
    const ex = vec2(WAKE_SLOPE_DX, 0), ez = vec2(0, WAKE_SLOPE_DX);
    const wakeSlope = vec2(wakeHeight(c.add(ex)).sub(wakeHeight(c.sub(ex))), wakeHeight(c.add(ez)).sub(wakeHeight(c.sub(ez)))).div(2 * WAKE_SLOPE_DX);
    const slope = underwater.slope.add(wakeSlope);
    return underwater.waterLevel.add(wakeHeight(c)).add(slope.dot(xz.sub(c)));
}

/** Per pixel: under (1 / 0) and the signed distance of its near-plane point to the surface (m). */
export function lensNode(cam: SceneCamera): { under: any; dist: any } {
    const p: any = nearPoint(cam);
    const dist: any = p.y.sub(lensSurfaceNode(p.xz, cam)).toVar();
    return { under: select(dist.lessThan(0), float(1), float(0)), dist };
}

export function underwaterComposite(o: { base: any; aerial: any; depth: any; camera: SceneCamera; illuminanceAt: (p: any) => { direct: any; indirect: any } }): any {
    return Fn(() => {
        const out = vec4(o.aerial).toVar();
        If(underwater.active.greaterThan(0.5), () => {
            const cam = o.camera;
            const lens = lensNode(cam);
            const d = o.depth.toVar();
            // The view ray and the distance to the visible surface (far: 200 m of water, beyond which it is opaque).
            const viewPos: any = getViewPosition(screenUV, d, cam.projInv);
            const dist = select(isFarDepth(d), float(200), length(viewPos)).toVar();
            const dirW: any = normalize(cam.world.mul(vec4(viewPos.xyz, 0)).xyz);
            // The part of the ray under the surface (underwater/optics.ts underwaterLength, with the local level).
            const level = underwater.waterLevel;
            const camY = cam.position.y;
            const tSurf = level.sub(camY).div(select(abs(dirW.y).lessThan(1e-6), float(1e-6), dirW.y));
            // The ray starts in the water where the pixel's near-plane point is under the surface (not where
            // the camera is below the mean level: on the waterline that is neither, and a crest covers it);
            // going down it stays in, going up it leaves at the level.
            const wetLen = select(dirW.y.lessThan(0), dist, min(dist, max(float(0), tSurf))).toVar();
            // Above the waterline, a ray that slipped under the water mesh (grazing, between its vertices, or
            // past its edge) shows what lies under the sea: fogged too, through the water above its point
            // (optics.ts sunkHit, sunkLength). Only these pixels pay for the wave sum.
            const wet = lens.under.toVar();
            If(wet.lessThan(0.5), () => {
                const hit: any = cam.position.add(dirW.mul(dist));
                const under = surfaceHeightNode(hit.xz).sub(hit.y);
                wet.assign(select(under.greaterThan(float(SUNK_TOLERANCE_M).add(dist.mul(SUNK_TOLERANCE_PER_M))), float(1), float(0)));
                wetLen.assign(min(dist, max(float(0), under).div(max(abs(dirW.y), 1e-3))));
            });
            // In-scattered light: the body colour lit by the sky and sun at the surface above the camera,
            // dimmed with depth below it, brighter looking up.
            const light = o.illuminanceAt(vec3(cam.position.x, level, cam.position.z));
            const sigma = vec3(optics.sigma).mul(UNDERWATER_SIGMA_SCALE);
            const depthBelow = max(float(0), level.sub(camY));
            const down = exp(sigma.mul(depthBelow).negate());
            const up = smoothstep(float(-0.5), float(1), dirW.y).mul(0.6).add(0.4);
            const inscatter = vec3(optics.body as never).mul(vec3(light.direct).add(vec3(light.indirect))).mul(1 / Math.PI).mul(down).mul(up);
            const T = exp(sigma.mul(wetLen).negate());
            // What the ray reaches: the scene, or — where nothing was drawn — the sky, which only takram's
            // aerial perspective adds (the scene pass's colour there is black: looking up through a gap, or
            // past the water mesh's edge, those pixels came out black).
            const behind = select(isFarDepth(d), vec3(o.aerial.rgb), vec3(o.base.rgb));
            const fogged = behind.mul(T).add(vec3(1).sub(T).mul(inscatter));
            // select, not mix: a NaN in the unused branch would survive a 0 weight.
            const under = select(wet.greaterThan(0.5), fogged, vec3(o.aerial.rgb));
            // A clean split: the waterline's ribbon is the surface itself seen edge-on (underside.ts).
            out.rgb.assign(under);
        });
        return out;
    })();
}
