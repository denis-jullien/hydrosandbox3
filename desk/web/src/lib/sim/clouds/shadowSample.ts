// Takram-clouds sun shadow for sun-lit materials (hull, foils, water), without importing takram: the
// near (±6 km) and far (±60 km) beer shadow maps the clouds renderer draws into these targets, their
// frames, and the lookup. Texels: r front depth (km), g mean extinction, b max optical depth, a tail;
// below the clouds the optical depth is b + a. Near is used where its texel lies more than 10 % of
// the map width from every edge, blended into far over that 10 % band; far fades out over its own
// 10 % edge band.
import { HalfFloatType, Vector3 } from 'three';
import { RenderTarget } from 'three/webgpu';
import { Fn, If, dot, exp, float, min, mix, smoothstep, texture, uniform, vec2 } from 'three/tsl';

export const takramShadowTarget = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });
export const takramFarShadowTarget = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });

const mapFrame = (halfExtent: number) => ({
    centre: uniform(new Vector3()),
    right: uniform(new Vector3(1, 0, 0)),
    up: uniform(new Vector3(0, 0, -1)),
    halfExtent: uniform(halfExtent),
});
export type MapFrame = ReturnType<typeof mapFrame>;

export const takramShadow = {
    /** 1 while the takram clouds draw with the sun up (set by the clouds renderer). */
    enabled: uniform(0),
    near: mapFrame(6000),
    far: mapFrame(60000),
};

const nearMap = texture(takramShadowTarget.texture);
const farMap = texture(takramFarShadowTarget.texture);

/* eslint-disable @typescript-eslint/no-explicit-any */
const mapUv = (p: any, f: MapFrame): any => {
    const d = p.sub(f.centre);
    return vec2(dot(d, f.right), dot(d, f.up)).div(f.halfExtent.mul(2)).add(0.5);
};
const edge = (st: any): any => min(min(st.x, st.y), min(float(1).sub(st.x), float(1).sub(st.y)));
const opticalDepth = (map: any, st: any): any => {
    const t = map.sample(st).level(float(0));
    return t.b.add(t.a);
};

/** Direct-sun transmittance through the takram clouds above world position p (1 off the maps). */
export const takramCloudShadow = Fn(([p]: [any]) => {
    const s = takramShadow;
    const stN = mapUv(p, s.near).toVar();
    const stF = mapUv(p, s.far).toVar();
    const eN = edge(stN).toVar();
    const eF = edge(stF).toVar();
    const od = float(0).toVar();
    If(eN.greaterThan(0.1), () => {
        od.assign(opticalDepth(nearMap, stN));
    }).ElseIf(eF.greaterThan(0), () => {
        const far = opticalDepth(farMap, stF).mul(smoothstep(float(0), float(0.1), eF)).toVar();
        If(eN.greaterThan(0), () => {
            od.assign(mix(far, opticalDepth(nearMap, stN), eN.div(0.1)));
        }).Else(() => {
            od.assign(far);
        });
    });
    return exp(od.negate());
});
