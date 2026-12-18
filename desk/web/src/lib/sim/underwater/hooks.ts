// What the underwater nodes read (module uniforms, so node graphs are built once) and the per-frame update
// (Underwater.svelte): whether the path runs, the local water level and slope, the camera floor,
// and the sky environment the underside samples. takram keeps the real camera (its constrainCamera).
import { CubeTexture, Vector2, Vector3, type Texture } from 'three';
import { cubeTexture, mix, uniform } from 'three/tsl';
import { cameraFloor, underwaterActive } from './state';

export const underwater = {
    active: uniform(0),
    /** The waves' height at the camera, and their slope there (dη/dx, dη/dz): the lens test's plane (the
     *  near plane is ~10 cm across, the waves flat over it). */
    waterLevel: uniform(0),
    slope: uniform(new Vector2()),
    /** The sun's direction (world; AtmosphereSky sets it): the glints from below. */
    sunDir: uniform(new Vector3(0, 1, 0)),
    state: { active: false, floor: -8, waterLevel: 0 },
};

const BLANK_SKY = new CubeTexture();
/** The sky (+ clouds) environment the underside shows through the surface (AtmosphereSky sets it, every
 *  frame while the clouds run): the current cube, the previous one and the fade between them — the clouds' cube refreshes about
 *  once a second and the view jumped at each refresh. The cubes are read directly (sharp: no PMREM). */
export const underwaterSky = { cube: BLANK_SKY as Texture, previous: BLANK_SKY as Texture, blend: uniform(1) };
type Sample = { cur: { value: Texture }; prev: { value: Texture } };
const samples = new Map<unknown, Sample>();

export function setUnderwaterSky(cube: Texture, previous: Texture = cube, fade = 1): void {
    underwaterSky.cube = cube;
    underwaterSky.previous = previous;
    underwaterSky.blend.value = fade;
    for (const s of samples.values()) {
        if (s.cur.value !== cube) s.cur.value = cube;
        if (s.prev.value !== previous) s.prev.value = previous;
    }
}
/** The sky's radiance along a world direction: the previous cube faded into the current one. Made once per
 *  material, released with it (releaseUnderwaterSky). */
export function underwaterSkySample(dir: unknown): unknown {
    const cur = cubeTexture(underwaterSky.cube as never, dir as never), prev = cubeTexture(underwaterSky.previous as never, dir as never);
    const node = mix(prev, cur, underwaterSky.blend);
    samples.set(node, { cur: cur as unknown as Sample['cur'], prev: prev as unknown as Sample['prev'] });
    return node;
}
/** Back to the blank sky and the path off (the scene unmounted: its cubes are disposed). */
export function resetUnderwater(): void {
    setUnderwaterSky(BLANK_SKY);
    underwater.active.value = 0;
    underwater.state.active = false;
}
export function releaseUnderwaterSky(n: unknown): void {
    samples.delete(n);
}

export function updateUnderwater(i: { camY: number; localWater: number; slope: [number, number]; seabed: boolean; seabedDepth: number }): void {
    const active = underwaterActive(i.camY, i.localWater);
    const floor = cameraFloor(i.seabed, i.seabedDepth);
    underwater.active.value = active ? 1 : 0;
    underwater.waterLevel.value = i.localWater;
    underwater.slope.value.set(i.slope[0], i.slope[1]);
    Object.assign(underwater.state, { active, floor, waterLevel: i.localWater });
}
