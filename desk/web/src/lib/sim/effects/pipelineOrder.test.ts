import { describe, expect, it } from 'vitest';
import { pipelineKey, pipelineOrder } from './pipelineOrder';

const all = { ao: true, traa: true, bloom: true };
const atmo = { clouds: true, fluid: true, aa: 'smaa' as const };

describe('the post chain order (spec: AO before the haze, TRAA before the spray, bloom after it)', () => {
    it('every effect on, with the clouds and the spray: no FXAA / SMAA after TRAA', () => {
        expect(pipelineOrder(all, atmo)).toEqual(['scene', 'ao', 'aerial', 'clouds', 'underwater', 'traa', 'fluid', 'bloom', 'tonemap']);
    });
    it('without TRAA the tier AA runs last', () => {
        expect(pipelineOrder({ ...all, traa: false }, atmo).at(-1)).toBe('smaa');
        expect(pipelineOrder({ ...all, traa: false }, { ...atmo, aa: 'fxaa' }).at(-1)).toBe('fxaa');
    });
    it('nothing optional: the aerial perspective (it paints the sky) still runs', () => {
        expect(pipelineOrder({ ao: false, traa: false, bloom: false }, { clouds: false, fluid: false, aa: 'fxaa' }))
            .toEqual(['scene', 'aerial', 'underwater', 'tonemap', 'fxaa']);
    });
    it('the underwater stage follows the haze and the clouds, before TRAA (it is jittered with the scene)', () => {
        const o = pipelineOrder({ ao: false, traa: true, bloom: false }, { clouds: false, fluid: false, aa: 'smaa' });
        expect(o.indexOf('underwater')).toBe(o.indexOf('aerial') + 1);
        expect(o.indexOf('underwater')).toBeLessThan(o.indexOf('traa'));
    });
    it('the spray is composited after the TRAA resolve (Review Focus 3: no ghosting, no jitter)', () => {
        const o = pipelineOrder(all, atmo);
        expect(o.indexOf('fluid')).toBeGreaterThan(o.indexOf('traa'));
    });
});

describe('what rebuilds the post chain (final review: every rebuild costs memory in takram\'s sky node)', () => {
    it('bloom, TRAA and AO do; the reflection (its own pass) and specular AA (a water uniform) do not', () => {
        const base = { reflection: true, bloom: true, specularAA: true, traa: true, ao: true };
        expect(pipelineKey({ ...base, reflection: false })).toBe(pipelineKey(base));
        expect(pipelineKey({ ...base, specularAA: false })).toBe(pipelineKey(base));
        for (const f of ['bloom', 'traa', 'ao'] as const) expect(pipelineKey({ ...base, [f]: false })).not.toBe(pipelineKey(base));
    });
});
