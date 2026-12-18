// takram cloudsResolve.frag (TEMPORAL_UPSCALE) in TSL. Every full-res pixel reprojects the history
// along the closest-depth velocity of its 3×3 low-res neighbourhood, variance-clipped against the new
// texels (γ = 2) sampled bilinearly at the pixel (takram's vec2 varianceClipping): a per-texel box
// would clamp whole 4×4 blocks alike. The pixel marched this frame averages its new texel into that
// clipped history (temporal.marchedPixel: the march's per-frame start jitter averages out instead of
// flickering, where takram takes it outright); the others step towards their clipped value by
// temporal.historyBlend (a quarter near the box, all of it far out) rather than snapping. Both showed
// most on thin clouds against the terrain.
// Also resolves the light-shaft shadow length (history aux .x) and passes the nearest front depth
// (.y), both km.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { NodeMaterial, type RenderTarget } from 'three/webgpu';
import { Fn, If, abs, clamp, float, ivec2, max, mix, outputStruct, property, screenCoordinate, select, texture, vec2, vec4 } from 'three/tsl';
import type { PassUniforms } from './cloudsPass';
import type { HistoryNodes } from './history';
import { HISTORY_BLEND_MIN, MARCHED_WEIGHT } from './temporal';

type N = any;
const VARIANCE_GAMMA = 2;
const NEIGHBORS = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 0], [0, 1], [1, -1], [1, 0], [1, 1]];
const CROSS = [[1, 0], [0, -1], [0, 1], [-1, 0]];

// Playdead's AABB clip, and how far out of the box the history was (ma: 1 at the box).
const clipAABB = (current: N, history: N, minColor: N, maxColor: N): { clipped: N; ma: N } => {
    const pClip = maxColor.rgb.add(minColor.rgb).mul(0.5);
    const eClip = maxColor.rgb.sub(minColor.rgb).mul(0.5).add(1e-7);
    const vClip = history.sub(vec4(pClip, current.a));
    const a: N = abs(vClip.xyz.div(eClip));
    const ma = max(a.x, max(a.y, a.z));
    return { clipped: select(ma.greaterThan(1), vec4(pClip, current.a).add(vClip.div(ma)), history), ma };
};
// temporal.historyBlend.
const historyBlend = (ma: N): N => clamp(ma.sub(1).mul(0.5).add(HISTORY_BLEND_MIN), HISTORY_BLEND_MIN, 1);

export function createResolveMaterial(pu: PassUniforms, low: RenderTarget, history: HistoryNodes): NodeMaterial {
    const colorTex = texture(low.textures[0]);
    const dvTex = texture(low.textures[1]);
    const auxTex = texture(low.textures[2]);
    const colorOut = property('vec4');
    const auxOut = property('vec4');
    const main = Fn(() => {
        const p: N = screenCoordinate.xy.floor().toVar();
        const lowMax: N = ivec2(pu.lowResolution).sub(1);
        const lowCoord: N = ivec2(p.div(4).floor()).toVar();
        const at = (tex: N, dx: number, dy: number): N => tex.load(clamp(lowCoord.add(ivec2(dx, dy)), ivec2(0, 0) as N, lowMax));
        const current = at(colorTex, 0, 0).toVar();
        const out = current.toVar();
        const shadowLength = at(auxTex, 0, 0).x.toVar();
        const frontDepth = at(dvTex, 0, 0).x.toVar();   // km; steadier below: the closest of the 3×3
        const sub = p.sub(p.div(4).floor().mul(4));
        const marched = sub.x.equal(pu.currentSub.x).and(sub.y.equal(pu.currentSub.y)).toVar();
        const best = vec4(1e7, 0, 0, 0).toVar();
        for (const [x, y] of NEIGHBORS) {
            const n = at(dvTex, x, y).toVar();
            If(n.x.lessThan(best.x), () => {
                best.assign(n);
            });
        }
        const uvP: N = p.add(0.5).div(pu.fullResolution).toVar();
        const prevUv = uvP.sub(best.yz).toVar();
        // Low-res UV of this pixel (low texel k covers full-res pixels 4k … 4k + 3).
        const lowUv: N = uvP.mul(pu.fullResolution).div(pu.lowResolution.mul(4)).toVar();
        const lowTexel: N = vec2(1).div(pu.lowResolution);
        If(marched.not(), () => {
            // The texel marched this frame moves between sub-pixels: the closest front of the 3×3
            // neighbourhood is steadier for the composite's haze clamp.
            frontDepth.assign(best.x);
            // No history yet (after a reset) or rejected: start from the upsampled new frame.
            out.assign(texture(low.textures[0], lowUv).level(float(0)));
            shadowLength.assign(texture(low.textures[2], lowUv).level(float(0)).x);
        });
        If(pu.historyValid.greaterThan(0.5).and(prevUv.x.greaterThanEqual(0)).and(prevUv.x.lessThanEqual(1)).and(prevUv.y.greaterThanEqual(0)).and(prevUv.y.lessThanEqual(1)), () => {
            // Variance clipping (Salvi 2016) over the new texels around the pixel, bilinear.
            const m1 = vec4(0).toVar();
            const m2 = vec4(0).toVar();
            const s1 = float(0).toVar();
            const s2 = float(0).toVar();
            for (const [x, y] of [[0, 0], ...CROSS]) {
                const at2 = lowUv.add(vec2(x, y).mul(lowTexel));
                const n = texture(low.textures[0], at2).level(float(0));
                const s = texture(low.textures[2], at2).level(float(0)).x;
                m1.addAssign(n);
                m2.addAssign(n.mul(n));
                s1.addAssign(s);
                s2.addAssign(s.mul(s));
            }
            const mean = m1.div(5);
            const sigma = max(m2.div(5).sub(mean.mul(mean)), vec4(0)).sqrt().mul(VARIANCE_GAMMA);
            const minColor = mean.sub(sigma);
            const maxColor = mean.add(sigma);
            const prev = history.color.sample(prevUv).level(float(0)).toVar();
            const c = clipAABB(clamp(mean, minColor, maxColor), prev, minColor, maxColor);
            If(marched, () => {
                out.assign(mix(c.clipped, current, MARCHED_WEIGHT));
            }).Else(() => {
                out.assign(mix(prev, c.clipped, historyBlend(c.ma)));
                const sMean = s1.div(5);
                const sSigma = max(s2.div(5).sub(sMean.mul(sMean)), float(0)).sqrt().mul(VARIANCE_GAMMA);
                shadowLength.assign(clamp(history.aux.sample(prevUv).level(float(0)).x, sMean.sub(sSigma), sMean.add(sSigma)));
            });
        });
        // Finite outputs only (|x| < 1e20 is false for NaN / Inf with ordered comparisons, as
        // Tint emits on Vulkan; WGSL lets fast-math backends assume no NaN): the history must never keep one.
        const finite = (x: N, fallback: N): N => select((abs(x) as N).lessThan(1e20), x, fallback);
        colorOut.assign(max(vec4(finite(out.x, float(0)), finite(out.y, float(0)), finite(out.z, float(0)), finite(out.w, float(0))), vec4(float(0))));
        auxOut.assign(vec4(max(finite(shadowLength, float(0)), float(0)), finite(frontDepth, float(1e4)), 0, 1));
        return colorOut;
    });
    const material = new NodeMaterial();
    material.colorNode = main();
    material.outputNode = outputStruct(colorOut, auxOut);
    material.name = 'TakramCloudsResolve';
    return material;
}
