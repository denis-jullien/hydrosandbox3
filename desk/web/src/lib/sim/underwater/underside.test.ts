import { describe, expect, it } from 'vitest';
import { BackSide, DataTexture, DepthTexture } from 'three';
import { float, positionLocal, vec3 } from 'three/tsl';
import { mottleFactor } from './optics';
import { createUndersideMaterial, undersideComponents, undersideVisible, undersideWarp } from './underside';
import { underwater, updateUnderwater } from './hooks';

describe('the water from below', () => {
    // Unlit and not emission at a fixed level: takram's exposure (×46 at dusk, far more at night) blew a
    // constant ceiling and foam to white once the sun was low. Lit by the sky and sun at the surface instead.
    it('a back-face unlit material sharing the water vertex displacement, lit by the illuminance at the surface', () => {
        const at: unknown[] = [];
        const illuminanceAt = (p: unknown) => { at.push(p); return { direct: vec3(1), indirect: vec3(1) }; };
        const m = createUndersideMaterial({ positionNode: positionLocal, normalWorld: vec3(0, 1, 0), foam: float(0), refraction: new DataTexture(), refractionDepth: new DepthTexture(1, 1), illuminanceAt });
        expect(m.side).toBe(BackSide);
        expect(m.positionNode).toBe(positionLocal);
        expect((m as { isMeshBasicNodeMaterial?: boolean }).isMeshBasicNodeMaterial).toBe(true);
        expect(m.colorNode).toBeTruthy();
        expect(at.length).toBe(1);
        m.dispose();
    });
    // A working sim to study control: from below the vessel stays visible at any angle — no Snell's window
    // gating what is behind (refract only places the glints); the ripples' mottle never darkens past a floor,
    // and over the vessel it acts at 35 % (optics.ts mottleFactor).
    it('the mottle keeps the scene behind visible: ≥ 0.25 on the sky, ≥ ~0.74 over the vessel, even beyond the critical angle', () => {
        expect(mottleFactor(0.1, 0.9, true)).toBeGreaterThanOrEqual(0.25);       // a facet tilted past the critical angle
        expect(mottleFactor(0.1, 0.9, false)).toBeGreaterThan(0.73);
        expect(mottleFactor(0.9, 0.9, true)).toBe(1);                            // flat: no change
        expect(mottleFactor(1, 0.7, true)).toBeGreaterThan(1);                   // facing the eye: brighter
    });
    it('the scene above warped by the surface tilt × the warp strength, through the distance behind', () => {
        const m = createUndersideMaterial({ positionNode: positionLocal, normalWorld: vec3(0, 1, 0), foam: float(0), refraction: new DataTexture(), refractionDepth: new DepthTexture(1, 1), illuminanceAt: () => ({ direct: vec3(1), indirect: vec3(1) }) });
        const found = new Set<unknown>();
        (m.colorNode as unknown as { traverse(f: (c: unknown) => void): void }).traverse((c) => found.add(c));
        expect(found.has(undersideWarp)).toBe(true);
        m.dispose();
    });
    // The warp follows the wave geometry only (the user, 2026-10-04: with the ripple layers it swam):
    // its own normal, not the shading one.
    it('the warp reads the geometric normal it is given, not the shading normal', () => {
        const shading = vec3(0.1, 1, 0), geometric = vec3(0, 1, 0.2);
        const m = createUndersideMaterial({ positionNode: positionLocal, normalWorld: shading, warpNormal: geometric, foam: float(0), refraction: new DataTexture(), refractionDepth: new DepthTexture(1, 1), illuminanceAt: () => ({ direct: vec3(1), indirect: vec3(1) }) });
        const found = new Set<unknown>();
        (m.colorNode as unknown as { traverse(f: (c: unknown) => void): void }).traverse((c) => found.add(c));
        expect(found.has(geometric)).toBe(true);
        m.dispose();
    });
    // Selectable components (the user, 2026-10-05): the ripples' mottled light and the sun's glints read the
    // ripple normal (shading only — the warp stays on the geometry); each, and the mirror, behind a switch.
    it('the ripple normal and the three component switches are in its colour', () => {
        const ripple = vec3(0.05, 1, 0.02);
        const m = createUndersideMaterial({ positionNode: positionLocal, normalWorld: vec3(0, 1, 0), rippleNormal: ripple, foam: float(0), refraction: new DataTexture(), refractionDepth: new DepthTexture(1, 1), illuminanceAt: () => ({ direct: vec3(1), indirect: vec3(1) }) });
        const found = new Set<unknown>();
        (m.colorNode as unknown as { traverse(f: (c: unknown) => void): void }).traverse((c) => found.add(c));
        expect(found.has(ripple)).toBe(true);
        for (const k of ['ripples', 'glints', 'mirror'] as const) expect(found.has(undersideComponents[k])).toBe(true);
        expect(found.has(underwater.sunDir)).toBe(true);
        m.dispose();
    });
    it('shown only while the underwater path runs', () => {
        updateUnderwater({ camY: 50, localWater: 0, slope: [0, 0], seabed: true, seabedDepth: 8 });
        expect(undersideVisible()).toBe(false);
        updateUnderwater({ camY: -1, localWater: 0, slope: [0, 0], seabed: true, seabedDepth: 8 });
        expect(undersideVisible()).toBe(true);
    });
});
