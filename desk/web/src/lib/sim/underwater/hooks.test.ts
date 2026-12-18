import { describe, expect, it } from 'vitest';
import { underwater, updateUnderwater } from './hooks';

const frame = (o: Partial<Parameters<typeof updateUnderwater>[0]>) =>
    updateUnderwater({ camY: 20, localWater: 0, slope: [0, 0], seabed: true, seabedDepth: 8, ...o });

describe('underwater hooks', () => {
    it('active near / below the water, with the floor', () => {
        frame({ camY: 20 });
        expect(underwater.active.value).toBe(0);
        frame({ camY: -1, localWater: 0.1, seabedDepth: 12, slope: [0.2, -0.1] });
        expect(underwater.active.value).toBe(1);
        expect(underwater.state.floor).toBe(-12);
        expect(underwater.waterLevel.value).toBeCloseTo(0.1);
        expect([underwater.slope.value.x, underwater.slope.value.y]).toEqual([0.2, -0.1]);
        frame({ camY: -1, localWater: 0.1, seabed: false, seabedDepth: 12 });
        expect(underwater.state.floor).toBe(-30);
    });
});

// The clouds' cube refreshes about once a second: the underside crossfades from the previous cube to the
// current one (it jumped at each refresh), reading both cubes directly (sharp, no PMREM to regenerate).
describe('the sky the underside sees', () => {
    const textures = (n: unknown) => { const s = new Set<unknown>(); (n as { traverse(f: (c: { value?: { isTexture?: boolean } }) => void): void }).traverse((c) => { if (c.value?.isTexture) s.add(c.value); }); return s; };
    it('every sample reads the current and the previous cube, blended by the fade; released ones no longer follow', async () => {
        const { CubeTexture } = await import('three');
        const { vec3 } = await import('three/tsl');
        const { releaseUnderwaterSky, setUnderwaterSky, underwaterSky, underwaterSkySample } = await import('./hooks');
        const node = underwaterSkySample(vec3(0, 1, 0));
        const a = new CubeTexture(), b = new CubeTexture(), c = new CubeTexture();
        setUnderwaterSky(b, a, 0.25);
        expect(textures(node)).toEqual(new Set([a, b]));
        expect(underwaterSky.blend.value).toBe(0.25);
        setUnderwaterSky(c);                                  // no clouds: one cube, no fade
        expect(textures(node)).toEqual(new Set([c]));
        expect(underwaterSky.blend.value).toBe(1);
        expect(textures(underwaterSkySample(vec3(1, 0, 0)))).toEqual(new Set([c]));   // made later: the current ones
        releaseUnderwaterSky(node);
        setUnderwaterSky(a, b, 0.5);
        expect(textures(node)).toEqual(new Set([c]));
    });
});

describe('reset on unmount', () => {
    it('the path off and the blank sky back', async () => {
        const { CubeTexture } = await import('three');
        const { resetUnderwater, setUnderwaterSky, underwaterSky } = await import('./hooks');
        frame({ camY: -1 });
        setUnderwaterSky(new CubeTexture(), new CubeTexture(), 0.3);
        resetUnderwater();
        expect(underwater.active.value).toBe(0);
        expect(underwater.state.active).toBe(false);
        expect(underwaterSky.cube).toBe(underwaterSky.previous);
        expect(underwaterSky.blend.value).toBe(1);
    });
});
