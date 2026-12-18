// The sun's shadow map as a visibility node (read as three's ShadowNode reads it: sprayOptics.shadowCoord),
// PCF 2×2, 1 without a comparable map — the spray's.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DepthTexture, LessEqualCompare, Matrix4 } from 'three';
import { float, mix, select, texture, uniform, vec2 } from 'three/tsl';
import { biasedShadowDepth } from '$lib/sim/depthBuffer';
import { comparableShadowMap, sunShadow, tslShadowCoord, tslShadowInside } from './fluid/sprayOptics';

export function createSunShadowSampler() {
    const placeholder = (() => { const t = new DepthTexture(1, 1); t.compareFunction = LessEqualCompare; return t; })();
    const tex: any = texture(placeholder);
    const u = {
        on: uniform(0), bias: uniform(0), texel: uniform(1 / 1024),
        matrix: uniform(new Matrix4()).onRenderUpdate(() => { const L = sunShadow.light; if (L) u.matrix.value.copy(L.shadow.matrix); }),
    };
    return {
        visibility(pW: any): any {
            const c: any = tslShadowCoord(u.matrix, pW);
            const z: any = biasedShadowDepth(c.z, u.bias);
            const tap = (dx: number, dy: number): any => tex.sample(c.xy.add(vec2(dx, dy).mul(u.texel))).compare(z);
            const pcf: any = tap(-0.5, -0.5).add(tap(0.5, -0.5)).add(tap(-0.5, 0.5)).add(tap(0.5, 0.5)).mul(0.25);
            return mix(float(1), select(tslShadowInside(c), pcf, float(1)), u.on);
        },
        /** Each frame: the current sun's map (or the placeholder), bias and texel. */
        sync(): void {
            const L = sunShadow.light, map = comparableShadowMap(L);
            tex.value = map ?? placeholder;
            u.on.value = map ? 1 : 0;
            if (L) { u.bias.value = L.shadow.bias; u.texel.value = 1 / L.shadow.mapSize.width; }
        },
        dispose(): void { placeholder.dispose(); },
    };
}
