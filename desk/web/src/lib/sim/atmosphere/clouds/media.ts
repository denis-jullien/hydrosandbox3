// takram clouds.glsl + parameters.glsl in TSL: the cloud-layer uniforms, weather sampling and the
// participating media (density, scattering, extinction). ECEF metres.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector2, Vector3, Vector4 } from 'three';
import { If, dot, exp, float, length, max, mix, normalize, pow, saturate, uniform, vec3, vec4 } from 'three/tsl';
import type { LayerUniformValues } from './layers';
import { remapClamped } from './geometry';

type N = any;

export const cloudsUniforms = {
    coverage: uniform(0.3),
    localWeatherRepeat: uniform(new Vector2(100, 100)),
    localWeatherOffset: uniform(new Vector2()),
    shapeRepeat: uniform(new Vector3().setScalar(0.0003)),
    shapeOffset: uniform(new Vector3()),
    shapeDetailRepeat: uniform(new Vector3().setScalar(0.006)),
    shapeDetailOffset: uniform(new Vector3()),
    turbulenceRepeat: uniform(new Vector2(20, 20)),
    turbulenceDisplacement: uniform(350),
    scatteringCoefficient: uniform(1),
    absorptionCoefficient: uniform(0),
    skyLightScale: uniform(1),
    groundBounceScale: uniform(1),
    powderScale: uniform(0.8),
    powderExponent: uniform(150),
    minLayerHeights: uniform(new Vector4()),
    maxLayerHeights: uniform(new Vector4()),
    minIntervalHeights: uniform(new Vector3()),
    maxIntervalHeights: uniform(new Vector3()),
    densityScales: uniform(new Vector4()),
    shapeAmounts: uniform(new Vector4()),
    shapeDetailAmounts: uniform(new Vector4()),
    weatherExponents: uniform(new Vector4(1, 1, 1, 1)),
    shapeAlteringBiases: uniform(new Vector4()),
    coverageFilterWidths: uniform(new Vector4()),
    expTerms: uniform(new Vector4()),
    exponents: uniform(new Vector4()),
    linearTerms: uniform(new Vector4()),
    constantTerms: uniform(new Vector4()),
    minHeight: uniform(0),
    maxHeight: uniform(0),
    shadowBottomHeight: uniform(0),
    /** Top of the shadow-casting layers; 0 disables the beer shadow map lookups. */
    shadowTopHeight: uniform(0),
    shadowLayerMask: uniform(new Vector4()),
    // Haze (takram defaults).
    hazeDensityScale: uniform(3e-5),
    hazeExponent: uniform(1e-3),
    hazeScatteringCoefficient: uniform(0.9),
    hazeAbsorptionCoefficient: uniform(0.5),
};

export function setLayerUniforms(v: LayerUniformValues): void {
    const u = cloudsUniforms;
    u.minLayerHeights.value.fromArray(v.minLayerHeights);
    u.maxLayerHeights.value.fromArray(v.maxLayerHeights);
    u.minIntervalHeights.value.fromArray(v.minIntervalHeights);
    u.maxIntervalHeights.value.fromArray(v.maxIntervalHeights);
    u.densityScales.value.fromArray(v.densityScales);
    u.shapeAmounts.value.fromArray(v.shapeAmounts);
    u.shapeDetailAmounts.value.fromArray(v.shapeDetailAmounts);
    u.weatherExponents.value.fromArray(v.weatherExponents);
    u.shapeAlteringBiases.value.fromArray(v.shapeAlteringBiases);
    u.coverageFilterWidths.value.fromArray(v.coverageFilterWidths);
    u.expTerms.value.fromArray(v.expTerms);
    u.exponents.value.fromArray(v.exponents);
    u.linearTerms.value.fromArray(v.linearTerms);
    u.constantTerms.value.fromArray(v.constantTerms);
    u.minHeight.value = v.minHeight;
    u.maxHeight.value = v.maxHeight;
    u.shadowBottomHeight.value = v.shadowBottomHeight;
    u.shadowTopHeight.value = v.shadowTopHeight;
    u.shadowLayerMask.value.fromArray(v.shadowLayerMask);
}

/** Inside a gap between layers (nothing to sample). */
export function insideLayerIntervals(h: N): N {
    const u = cloudsUniforms;
    const inside = (c: 'x' | 'y' | 'z') => h.greaterThan(u.minIntervalHeights[c]).and(h.lessThan(u.maxIntervalHeights[c]));
    return inside('x').or(inside('y')).or(inside('z'));
}

export interface CloudTextureNodes {
    shape: N;
    shapeDetail: N;
    localWeather: N;
    turbulence: N;
    /** takram's spatiotemporal blue noise (the march's start jitter), or null. */
    stbn?: N | null;
}

export interface MediaOptions {
    shapeDetail: boolean;
    turbulence: boolean;
    /** Beer shadow maps: only the shadow-casting layers. */
    shadowMask: boolean;
}

export interface WeatherSample { heightFraction: N; density: N }
export interface MediaSample { weight: N; scattering: N; extinction: N }

export function createMedia(tex: CloudTextureNodes, opts: MediaOptions) {
    const u = cloudsUniforms;

    // Semi-circle rounding of the clouds towards the top.
    const shapeAltering = (hf: N): N => {
        const x = pow(hf, u.shapeAlteringBiases).mul(2).sub(1).clamp(-1, 1);
        return vec4(1).sub(x.mul(x));
    };
    const layerDensity = (hf: N): N => u.expTerms.mul(exp(u.exponents.mul(hf))).add(u.linearTerms.mul(hf)).add(u.constantTerms);

    function sampleWeather(uv: N, height: N, mipLevel: N): WeatherSample {
        const heightFraction = remapClamped(vec4(height), u.minLayerHeights, u.maxLayerHeights).toVar();
        let local = pow(tex.localWeather.sample(uv.mul(u.localWeatherRepeat).add(u.localWeatherOffset)).level(mipLevel), u.weatherExponents);
        if (opts.shadowMask) local = local.mul(u.shadowLayerMask);
        // Skybolt's coverage modulation.
        const factor = vec4(1).sub(u.coverage.mul(shapeAltering(heightFraction))).toVar();
        const density = remapClamped(mix(local, vec4(1), u.coverageFilterWidths), factor, factor.add(u.coverageFilterWidths)).toVar();
        return { heightFraction, density };
    }

    function sampleMedia(w: WeatherSample, position: N, uv: N, mipLevel: N, jitter: N): MediaSample {
        const evolution = normalize(position).negate().mul(length(u.localWeatherOffset).mul(2e4));
        let turbulence: N = vec3(0);
        if (opts.turbulence) {
            const t = tex.turbulence.sample(uv.mul(u.localWeatherRepeat).mul(u.turbulenceRepeat)).level(0).rgb;
            turbulence = t.mul(2).sub(1).mul(u.turbulenceDisplacement).mul(dot(w.density, remapClamped(w.heightFraction, vec4(0.3), vec4(0)))).toVar();
        }
        const shape = tex.shape.sample(position.add(evolution).add(turbulence).mul(u.shapeRepeat).add(u.shapeOffset)).level(0).r;
        const density = remapClamped(w.density, vec4(float(1).sub(shape)).mul(u.shapeAmounts), vec4(1)).toVar();
        if (opts.shapeDetail) {
            If(mipLevel.mul(0.5).add(jitter.sub(0.5).mul(0.5)).lessThan(0.5), () => {
                const detail = tex.shapeDetail.sample(position.add(turbulence).mul(u.shapeDetailRepeat).add(u.shapeDetailOffset)).level(0).r;
                // Fluffy at the top, whippy at the bottom.
                const modifier = mix(vec4(pow(detail, 6)), vec4(float(1).sub(detail)), remapClamped(w.heightFraction, vec4(0.2), vec4(0.4)));
                const m = mix(vec4(0), modifier, u.shapeDetailAmounts);
                density.assign(remapClamped(density.mul(2), m.mul(0.5), vec4(1)));
            });
        }
        const d: N = saturate(density.mul(u.densityScales).mul(layerDensity(w.heightFraction))).toVar();
        const sum = d.x.add(d.y).add(d.z).add(d.w).toVar();
        const scattering = sum.mul(u.scatteringCoefficient).toVar();
        return {
            weight: d.div(max(sum, 1e-7)),
            scattering,
            extinction: sum.mul(u.absorptionCoefficient).add(scattering).toVar(),
        };
    }

    return { sampleWeather, sampleMedia };
}

export type Media = ReturnType<typeof createMedia>;
