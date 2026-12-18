import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { guardedCloudsFrame, takramCloudsActive, takramCloudsUnavailable } from './cloudsState';
import { takramShadow } from '$lib/sim/clouds/shadowSample';

describe('takram clouds shared state', () => {
    it('starts inactive, available, with the material shadow off', () => {
        expect(get(takramCloudsActive)).toBe(false);
        expect(get(takramCloudsUnavailable)).toBe(false);
        expect(takramShadow.enabled.value).toBe(0);
    });
    it('exposes the near and far shadow-map frames to the materials', () => {
        expect(takramShadow.near.halfExtent.value).toBeGreaterThan(0);
        expect(takramShadow.far.halfExtent.value).toBeGreaterThan(takramShadow.near.halfExtent.value);
    });
});

describe('guardedCloudsFrame', () => {
    it('reports a failing clouds frame once instead of throwing into the render loop', () => {
        const errors: unknown[] = [];
        const ok = guardedCloudsFrame(() => { throw new Error('node build failed'); }, (e) => errors.push(e));
        expect(ok).toBe(false);
        expect(errors).toHaveLength(1);
        expect(guardedCloudsFrame(() => {}, (e) => errors.push(e))).toBe(true);
    });
});
