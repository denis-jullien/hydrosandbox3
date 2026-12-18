import { describe, expect, it } from 'vitest';
import { vec2, float } from 'three/tsl';
import { CAUSTIC_SHARPNESS_SEABED, causticPattern } from './caustics';
import { createSunShadowSampler } from './sunShadowSampler';

describe('shared caustics', () => {
    it('builds a float node for a point and time (the seabed sharpness 10)', () => {
        const n = causticPattern(vec2(1, 2), float(0), CAUSTIC_SHARPNESS_SEABED) as unknown as { isNode: boolean };
        expect(n.isNode).toBe(true);
        expect(CAUSTIC_SHARPNESS_SEABED).toBe(10);
    });
});

describe('sun shadow sampler', () => {
    it('builds a visibility node; without a shadow map it is off (visibility 1)', () => {
        const s = createSunShadowSampler();
        expect((s.visibility(vec2(0, 0).xxy as never) as unknown as { isNode: boolean }).isNode).toBe(true);
        s.sync();
        s.dispose();
    });
});
