import { describe, expect, it } from 'vitest';
import { vec2, vec4, float, uniform } from 'three/tsl';
import { Matrix4, Vector3 } from 'three';
import { lensNode, surfaceHeightNode, surfaceHeightParts, underwaterComposite } from './nodes';
import { wakeBands } from '$lib/sim/effects/waterHooks';

const isNode = (n: unknown) => (n as { isNode?: boolean }).isNode === true;

describe('underwater nodes (graphs build; the numbers are the TS twins’, checked live)', () => {
    it("the surface height includes the waves and both wake bands' heights × the exact-surface factor", () => {
        const p = surfaceHeightParts(vec2(1, 2));
        expect(p.factor).toBe(wakeBands.height);                  // X (exact surface) removes the wake heights here too
        const samples = (n: unknown) => { const found = new Set<unknown>(); (n as { traverse(f: (c: { referenceNode?: unknown }) => void): void }).traverse((c) => { if (c.referenceNode) found.add(c.referenceNode); }); return found; };
        expect(samples(p.broad).has(wakeBands.broad.tex)).toBe(true);
        expect(samples(p.strut).has(wakeBands.strut.tex)).toBe(true);
        expect(isNode(p.waves)).toBe(true);
        expect(isNode(surfaceHeightNode(vec2(1, 2)))).toBe(true);
    });
    it('the lens node gives under and dist; the composite returns a colour node', () => {
        const l = lensNode({ projInv: uniform(new Matrix4()), world: uniform(new Matrix4()), position: uniform(new Vector3()) });
        expect(isNode(l.under) && isNode(l.dist)).toBe(true);
        const c = underwaterComposite({ base: vec4(0, 0, 0, 1), aerial: vec4(1, 1, 1, 1), depth: float(0.5), camera: { projInv: uniform(new Matrix4()), world: uniform(new Matrix4()), position: uniform(new Vector3()) }, illuminanceAt: () => ({ direct: vec4(1).xyz, indirect: vec4(1).xyz }) });
        expect(isNode(c)).toBe(true);
    });
});

// In a post-processing pass three's camera nodes are the pass's own (an orthographic quad camera): the
// near-plane point and the fog distances came out of the wrong camera (the frame above the horizon was
// "above water" with the camera 3 m under). The scene camera's matrices come in as uniforms.
describe('the scene camera, not the pass camera', () => {
    const refs = (n: unknown) => { const s = new Set<unknown>(); (n as { traverse(f: (c: unknown) => void): void }).traverse((c) => s.add(c)); return s; };
    it('the lens and the composite read the camera uniforms they are given', async () => {
        const { Matrix4, Vector3 } = await import('three');
        const { uniform, cameraProjectionMatrixInverse, cameraWorldMatrix, cameraPosition } = await import('three/tsl');
        const cam = { projInv: uniform(new Matrix4()), world: uniform(new Matrix4()), position: uniform(new Vector3()) };
        const l = lensNode(cam);
        const r = refs(l.dist);
        expect(r.has(cam.projInv) && r.has(cam.world)).toBe(true);
        expect(r.has(cameraProjectionMatrixInverse) || r.has(cameraWorldMatrix)).toBe(false);
        const c = underwaterComposite({ base: vec4(0, 0, 0, 1), aerial: vec4(1), depth: float(0.5), camera: cam, illuminanceAt: () => ({ direct: vec4(1).xyz, indirect: vec4(1).xyz }) });
        expect(refs(c).has(cameraPosition)).toBe(false);
    });
});

// The lens test runs for every pixel while active: the waves come in as the plane at the camera (uniforms),
// not as the 64-term wave sum per pixel (which costs with a real sea; the calm test sea hid it).
describe('the lens test does not sum the waves per pixel', () => {
    it('its graph reads the level and slope uniforms, and calls no wave function', async () => {
        const { underwater } = await import('./hooks');
        const cam = { projInv: uniform(new Matrix4()), world: uniform(new Matrix4()), position: uniform(new Vector3()) };
        const nodes = (n: unknown) => { const s = new Set<{ type?: string }>(); (n as { traverse(f: (c: { type?: string }) => void): void }).traverse((c) => s.add(c)); return s; };
        const calls = (n: unknown) => [...nodes(n)].filter((c) => c.constructor.name === 'ShaderCallNodeInternal').length;
        const lens = nodes(lensNode(cam).dist);
        expect(lens.has(underwater.slope as never) && lens.has(underwater.waterLevel as never)).toBe(true);
        expect(calls(lensNode(cam).dist)).toBe(0);
        expect(calls(surfaceHeightNode(vec2(0, 0)))).toBeGreaterThan(0);      // the check's own premise: the wave sum is a call
    });
});
