// The water seen from below (spec §4, as amended for the control study): a back-face material on the
// water's own displaced geometry, see-through — the scene above the surface (the refraction prepass,
// rendered from this camera: the hull, the struts) or the sky along the view, warped by the surface's tilt
// and blurred by the distance behind it (the top water's blur through its thickness), so the hull just
// above stays clear and the sky ripples, with a faint sheen of the lit body colour at grazing angles. Not
// Snell's window: beyond 48.6° real water mirrors (total internal reflection) and hid the vessel from
// anywhere but straight under it; kept only edge-on (the waterline's bright strip in split shots). The
// trail's foam shows as brighter patches. Unlit: the ceiling and the
// foam lit by the sky and sun at the surface (as the fog's in-scatter, nodes.ts). Plain nodes (no Fn), so
// its graph can be inspected.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { BackSide, type Texture } from 'three';
import { MeshBasicNodeMaterial } from 'three/webgpu';
import { cameraFar, cameraNear, cameraPosition, cameraProjectionMatrix, cameraViewMatrix, exp, float, max, mix, normalize, perspectiveDepthToViewZ, positionView, positionWorld, pow, reflect, refract, screenUV, select, smoothstep, step, texture, textureLevel, uniform, vec2, vec3, vec4 } from 'three/tsl';
import { isFarDepth } from '$lib/sim/depthBuffer';
import { optics } from '$lib/sim/effects/waterHooks';
import { releaseUnderwaterSky, underwater, underwaterSkySample } from './hooks';
import { GRAZING_COS_FULL, GRAZING_COS_NONE, GRAZING_MAX, UNDERWATER_SIGMA_SCALE } from './optics';

const WATER_IOR = 1.333;

type Illuminance = (p: any) => { direct: any; indirect: any };

/** The ripple warp: the scene above shifted by the surface's tilt × this (screen), at full reach. */
export const undersideWarp = uniform(0.03);
const WARP_REACH_M = 1.5;                       // the warp's reach grows over this distance behind the surface
const BLUR_PER_M = 0.12, MAX_BLUR = 2.5;        // the top water's blur through its thickness (mip levels)
const SKY_WARP = 3;                             // the sky's direction tilted by the surface's tilt × warp × this
const SHEEN = 0.35;                             // the lit body colour's share at grazing incidence
const MIRROR_INSCATTER = 0.55;                  // the in-scatter looking just under the horizon (nodes.ts: ≈ 0.5)
/** The surface from below in selectable components (Graphics → from below; Underwater.svelte sets them):
 *  the ripples' mottled light, the sun's glints through the ripples, the grazing mirror. */
export const undersideComponents = { ripples: uniform(1), glints: uniform(1), mirror: uniform(1) };
const RIPPLE_TILT = 2.5;                        // the ripples' tilt from below (the top side's bump reads faint refracted)
const RIPPLE_FADE_NEAR = 40, RIPPLE_FADE_FAR = 160;   // m: the ripples fade out with distance (sub-pixel, they shimmer)
const SKY_RIPPLE = 0.6;                         // the sky's direction tilted by the ripples × this
const MOTTLE = 1.2;                             // the light's swing with the facets' transmission
const GLINT_POWER = 250, GLINT = 0.25;          // the sun through a facet: its sharpness, its strength (× the direct sun)

/** Fresnel transmission (Schlick, F0 0.02) for a ray from below at cos θ; 0 beyond the critical angle. */
const transmission = (cosI: any): any => {
    const k = float(1).sub(float(WATER_IOR * WATER_IOR).mul(float(1).sub(cosI.mul(cosI))));
    const cosT = max(k, float(0)).sqrt();
    return select(k.greaterThan(0), float(1).sub(float(0.02).add(float(0.98).mul(pow(float(1).sub(cosT), 5)))), float(0));
};

export function createUndersideMaterial(o: { positionNode: any; normalWorld: any; warpNormal?: any; rippleNormal?: any; foam: any; refraction: Texture; refractionDepth: Texture; illuminanceAt: Illuminance }): MeshBasicNodeMaterial {
    const m = new MeshBasicNodeMaterial({ side: BackSide });
    m.name = 'WaterUnderside';
    m.positionNode = o.positionNode;
    const n: any = normalize(o.normalWorld).negate();                      // pointing down, into the water
    const v: any = normalize(positionWorld.sub(cameraPosition));            // from the eye, going up
    // The distance behind the surface (m) at this pixel: the hull just above → little warp and blur, the sky
    // (far) → the full ripple (as the top water's blur through its thickness).
    const behind = perspectiveDepthToViewZ(texture(o.refractionDepth, screenUV).x, cameraNear, cameraFar);
    const gap = positionView.z.sub(behind).clamp(0, 1000);
    // The warp from the wave geometry only (warpNormal: the waves' and the wake's slopes — the ripple layers
    // of the shading normal made the scene behind swim).
    const nw: any = normalize(o.warpNormal ?? o.normalWorld).negate();
    // The tilt (its horizontal part) in view space: a screen offset whatever the camera's heading (the world
    // xz used directly was right for one heading only); screen y runs down.
    const tiltView: any = cameraViewMatrix.mul(vec4(nw.x, 0, nw.z, 0)).xyz;
    const warp = vec2(tiltView.x, tiltView.y.negate()).mul(undersideWarp).mul(gap.div(WARP_REACH_M).clamp(0, 1));
    // The shading normal: the geometry with the ripples (rippleNormal, the top side's ripple textures; shading
    // only — the warp stays on the geometry), faded out with distance; the geometry alone with them off.
    const rippleOn = undersideComponents.ripples.mul(float(1).sub(smoothstep(float(RIPPLE_FADE_NEAR), float(RIPPLE_FADE_FAR), positionWorld.sub(cameraPosition).length())));
    const rippleTilt: any = o.rippleNormal ? normalize(o.rippleNormal).sub(vec3(0, 1, 0)).mul(RIPPLE_TILT).mul(rippleOn) : vec3(0);
    const ns: any = normalize(n.negate().add(rippleTilt)).negate();         // down, into the water
    // Made once here, released with the material. The sky (only — the vessel stays on the geometry's warp)
    // through the ripple-tilted facets: its brightness broken into the mottled network of the photos.
    const sky: any = underwaterSkySample(normalize(v.add(vec3(nw.x, 0, nw.z).mul(undersideWarp.mul(SKY_WARP))).add(vec3(rippleTilt.x, 0, rippleTilt.z).mul(SKY_RIPPLE))));
    // The sky and sun at the surface above the camera, as radiance off a white diffuser.
    const light = o.illuminanceAt(vec3(cameraPosition.x, underwater.waterLevel, cameraPosition.z));
    const lit = vec3(light.direct).add(vec3(light.indirect)).mul(1 / Math.PI);
    // The prepass holds everything but the water, the strut's underwater part too (in front of the surface):
    // a warped read landing on it showed a ragged copy beside the real one. Only reads behind the surface
    // count; else the unwarped one (this pixel's, behind the surface — or the underside would not show).
    const warped = screenUV.add(warp);
    const inFront = perspectiveDepthToViewZ(texture(o.refractionDepth, warped).x, cameraNear, cameraFar).greaterThan(positionView.z);
    const uv = select(inFront, screenUV, warped);
    const above = select(isFarDepth(texture(o.refractionDepth, uv).x), vec3(sky), textureLevel(o.refraction, uv, gap.mul(BLUR_PER_M).clamp(0, MAX_BLUR)).rgb);
    const cosI = max(float(0), v.dot(n).negate());
    const sheen = pow(float(1).sub(cosI), 4).mul(SHEEN);
    // Never over the vessel (or anything drawn above the water): the control study needs it at every angle.
    const skyBehind = select(isFarDepth(texture(o.refractionDepth, uv).x), float(1), float(0));
    const cosR = max(float(0), v.dot(ns).negate());
    // Ripples: each facet passes the light above with its own Fresnel transmission — brighter facing the eye,
    // darker tilted towards the critical angle (the mottled network of the photos); gentler over the vessel.
    const mottle = float(1).add(transmission(cosR).sub(transmission(cosI)).mul(MOTTLE)).clamp(0.25, 1.8);
    const seenLight = mix(vec3(above), vec3(optics.body as never).mul(lit).mul(0.6), sheen);
    const seen = seenLight.mul(mix(float(1), mottle, skyBehind.mul(0.65).add(0.35)));
    // Glints: the sun through a facet that refracts it at the eye.
    const tAir: any = refract(v as any, ns as any, float(WATER_IOR));       // zero beyond the critical angle
    const through = step(float(1e-4), tAir.dot(tAir));
    const sunAlign = max(float(0), select(through.greaterThan(0.5), normalize(tAir), vec3(0, -1, 0)).dot(underwater.sunDir));
    const glint = vec3(light.direct).mul(pow(sunAlign, GLINT_POWER)).mul(GLINT).mul(undersideComponents.glints).mul(underwater.sunDir.y.greaterThan(0).select(float(1), float(0)));
    // Edge-on from below (the waterline's ribbon) the surface mirrors (optics.ts grazingMirror): the underwater
    // scene along the reflected ray — the prepass (it holds the strut, foils, seabed) where the reflected
    // point, as far again as the surface, projects into it; else, and with distance, the water's in-scatter.
    const r: any = reflect(v, n);                                           // going down, into the water
    const t = positionWorld.sub(cameraPosition).length();
    const q = cameraProjectionMatrix.mul(cameraViewMatrix.mul(vec4(positionWorld.add(r.mul(t)), 1)));
    const qUv = vec2(q.x.div(q.w).mul(0.5).add(0.5), q.y.div(q.w).mul(-0.5).add(0.5));
    const onScreen = qUv.x.greaterThan(0).and(qUv.x.lessThan(1)).and(qUv.y.greaterThan(0)).and(qUv.y.lessThan(1)).and(q.w.greaterThan(0));
    const hit = onScreen.and(isFarDepth(texture(o.refractionDepth, qUv).x).not());
    const sigma = vec3(optics.sigma).mul(UNDERWATER_SIGMA_SCALE);
    const depthBelow = max(float(0), underwater.waterLevel.sub(cameraPosition.y));
    const inscatter = vec3(optics.body as never).mul(lit).mul(exp(sigma.mul(depthBelow).negate())).mul(MIRROR_INSCATTER);
    const mirrored = mix(inscatter, textureLevel(o.refraction, qUv, float(0)).rgb, exp(sigma.mul(t).negate()).mul(select(hit, float(1), float(0))));
    // On the ripple-tilted facets (with ripples on): a mottled edge, as in the photos.
    const g = float(GRAZING_COS_NONE).sub(cosR).div(GRAZING_COS_NONE - GRAZING_COS_FULL).clamp(0, 1);
    const water = mix(seen, mirrored, g.mul(g).mul(float(3).sub(g.mul(2))).mul(GRAZING_MAX).mul(skyBehind).mul(undersideComponents.mirror)).add(glint);
    m.colorNode = mix(water, vec3(0.6, 0.65, 0.65).mul(lit), o.foam.clamp(0, 1));
    const dispose = m.dispose.bind(m);
    m.dispose = () => { releaseUnderwaterSky(sky); dispose(); };
    return m;
}

export const undersideVisible = (): boolean => underwater.state.active;
