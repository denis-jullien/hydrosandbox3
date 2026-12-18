import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { BAKE_STEP, BAKE_WINDOW, SEABED_SIZE, Seabed, bakeWindowOrigin, causticStrength, snapToCell } from './seabed';

describe('snapToCell', () => {
    it('snaps to the nearest cell multiple (the floor never swims)', () => {
        expect(snapToCell(12.4, 10)).toBe(10);
        expect(snapToCell(-15.1, 10)).toBe(-20);
        expect(snapToCell(0, 10)).toBe(0);
    });
});

describe('causticStrength', () => {
    it('grows with the sea state and vanishes with the sun below ~3°', () => {
        expect(causticStrength(1, 0.5)).toBeGreaterThan(causticStrength(0, 0.5));
        expect(causticStrength(1, 0.02)).toBe(0);
    });
});

describe('Seabed', () => {
    it('follows the boat snapped, at −depth, hidden when off', () => {
        const s = new Seabed();
        s.update({ x: 13, z: -27, depthM: 8, visible: true, seaHeightM: 0.3, sunDir: new Vector3(0, 1, 0) });
        expect([s.mesh.position.x, s.mesh.position.y, s.mesh.position.z]).toEqual([10, -8, -30]);
        expect(s.mesh.visible).toBe(true);
        s.update({ x: 13, z: -27, depthM: 8, visible: false, seaHeightM: 0.3, sunDir: new Vector3(0, 1, 0) });
        expect(s.mesh.visible).toBe(false);
        s.dispose();
    });
});

// The seabed's static colour (sand ripples, algae and rock patches: 7 noise octaves) depended only on
// the world position yet ran per pixel every frame (the refraction prepass at 1536×910: 0.41 → 0.24 ms).
// It is baked into a texture over a window that moves in steps; the caustics stay live.
describe('the seabed bake window', () => {
    it('always holds the seabed square (snapped to its cells) and moves only in whole steps', () => {
        for (let x = -1234; x <= 1234; x += 7.3) {
            const [ox, oz] = bakeWindowOrigin(x, -x * 0.6);
            const cx = snapToCell(x, 10), cz = snapToCell(-x * 0.6, 10);
            expect(cx - SEABED_SIZE / 2).toBeGreaterThanOrEqual(ox);
            expect(cx + SEABED_SIZE / 2).toBeLessThanOrEqual(ox + BAKE_WINDOW);
            expect(cz - SEABED_SIZE / 2).toBeGreaterThanOrEqual(oz);
            expect(cz + SEABED_SIZE / 2).toBeLessThanOrEqual(oz + BAKE_WINDOW);
            expect(Math.abs(((ox + BAKE_WINDOW / 2) / BAKE_STEP) % 1)).toBe(0);
        }
    });
    it('bakes on the first update, not again inside the window, again once the boat crosses a step', () => {
        const s = new Seabed();
        const previous = { tag: 'scene target' };
        let current: unknown = previous;
        const bakes: unknown[] = [];
        const renderer = {
            getRenderTarget: () => current,
            setRenderTarget: (t: unknown) => (current = t),
            render: () => bakes.push(current),
        };
        const at = (x: number) => s.update({ x, z: 0, depthM: 8, visible: true, seaHeightM: 0.3, sunDir: new Vector3(0, 1, 0), renderer: renderer as never });
        at(0);
        expect(bakes).toEqual([s.baked]);                     // into its own target …
        expect(current).toBe(previous);                       // … the renderer's target restored
        at(30);
        at(-40);
        expect(bakes).toHaveLength(1);
        at(70);                                               // the window's centre steps to 100 m
        expect(bakes).toHaveLength(2);
        s.dispose();
    });
});
