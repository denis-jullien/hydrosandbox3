import { describe, expect, it } from 'vitest';
import { holdSky, renderHiding, renderWithoutSky, restoreSky } from './skylessRender';

describe('rendering the water passes without the sky', () => {
    const scene = () => ({ background: 'sky', backgroundNode: 'skyNode' as unknown });

    it('the sky is off while the pass renders, back after', () => {
        const s = scene();
        let during: unknown[] = [];
        renderWithoutSky(s, () => { during = [s.background, s.backgroundNode]; });
        expect(during).toEqual([null, null]);
        expect([s.background, s.backgroundNode]).toEqual(['sky', 'skyNode']);
    });

    it('back even when the render throws', () => {
        const s = scene();
        expect(() => renderWithoutSky(s, () => { throw new Error('boom'); })).toThrow('boom');
        expect([s.background, s.backgroundNode]).toEqual(['sky', 'skyNode']);
    });

    it('held across a render three runs itself (the mirror: onBeforeRender → onAfterRender)', () => {
        const s = scene();
        const held = holdSky(s);
        expect([s.background, s.backgroundNode]).toEqual([null, null]);
        restoreSky(s, held);
        expect([s.background, s.backgroundNode]).toEqual(['sky', 'skyNode']);
    });
});

describe('renderHiding', () => {
    it('the objects hidden while the pass renders, each back to its own visibility after (also on a throw); null ones skipped', () => {
        const water = { visible: true }, fine = { visible: false }, terrain = { visible: true };
        let during: boolean[] = [];
        renderHiding([water, fine, null, terrain], () => { during = [water.visible, fine.visible, terrain.visible]; });
        expect(during).toEqual([false, false, false]);
        expect([water.visible, fine.visible, terrain.visible]).toEqual([true, false, true]);
        expect(() => renderHiding([water], () => { throw new Error('boom'); })).toThrow('boom');
        expect(water.visible).toBe(true);
    });
});
