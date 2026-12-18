import { describe, expect, it, vi } from 'vitest';
import { DirectionalLight, Layers, Matrix4, type Camera, PerspectiveCamera, Plane, Scene, Vector2, Vector3, Vector4, WebGPUCoordinateSystem } from 'three';
import { reflector } from 'three/tsl';
import { TERRAIN_LAYER, VESSEL_LAYER } from '$lib/sim/layers';
import { MIRROR_STRENGTH, createWaterReflection, lightMirrorLayers, mirrorLayers, mirrorProjection, mirrorStrength, setMirrorStrength } from './waterReflection';

describe("the water's mirror (spec: the terrain and the boat)", () => {
    it("the mirror camera sees the terrain's and the vessel's layers, not the default one (the water, the spray)", () => {
        const l: Layers = mirrorLayers();
        expect(l.isEnabled(TERRAIN_LAYER)).toBe(true);
        expect(l.isEnabled(VESSEL_LAYER)).toBe(true);
        expect(l.isEnabled(0)).toBe(false);
    });
});

describe('lightMirrorLayers', () => {
    it('lights the terrain and the vessel layers for the mirror camera', () => {
        const light = new DirectionalLight();
        lightMirrorLayers(light);
        expect(light.layers.isEnabled(TERRAIN_LAYER)).toBe(true);
        expect(light.layers.isEnabled(VESSEL_LAYER)).toBe(true);
        expect(light.layers.isEnabled(0)).toBe(true);
    });
    it("keeps its shadow camera on every layer: three would otherwise adopt the mirror camera's mask and drop the boat from the shadow map", () => {
        const light = new DirectionalLight();
        lightMirrorLayers(light);
        expect(light.shadow.camera.layers.mask & 0xfffffffe).not.toBe(0);
        expect(light.shadow.camera.layers.isEnabled(0)).toBe(true);
    });
});

describe("the mirror's strength (how much of the mirrored boat / terrain replaces the sky's reflection)", () => {
    it('a partial default (a perfect mirror read too strong), set by the Graphics panel within 0…1', () => {
        expect(MIRROR_STRENGTH).toBeGreaterThan(0.3);
        expect(MIRROR_STRENGTH).toBeLessThan(0.9);
        setMirrorStrength(1.7);
        expect(mirrorStrength.value).toBe(1);
        setMirrorStrength(-0.2);
        expect(mirrorStrength.value).toBe(0);
        setMirrorStrength(MIRROR_STRENGTH);
    });
});

// The scene renders with a reversed depth buffer (far = 0: float precision where the terrain is, km
// out). three's ReflectorNode builds the mirror's oblique projection for forward depth only; the
// reflection re-derives it (mirrorProjection) from a scene hook when the depth is reversed.
describe('the mirror under the reversed depth buffer', () => {
    const WATER = new Plane(new Vector3(0, 1, 0), 0);
    function camera(reversed: boolean): PerspectiveCamera {
        const c = new PerspectiveCamera(55, 2, 0.1, 200000);
        c.coordinateSystem = WebGPUCoordinateSystem;
        (c as unknown as { _reversedDepth: boolean })._reversedDepth = reversed;
        c.updateProjectionMatrix();
        c.position.set(0, 3, 0);
        c.lookAt(0, 2, -50);
        c.updateMatrixWorld();
        return c;
    }
    /** three's own mirror for `cam`: one reflector update, the stub renderer recording the virtual camera. */
    function threeMirror(cam: PerspectiveCamera): { proj: Matrix4; view: Matrix4 } {
        const refl = reflector({ resolutionScale: 0.5, depth: true, bounces: false }) as any;
        refl.target.rotateX(-Math.PI / 2);
        refl.target.updateMatrixWorld();
        let seen: { proj: Matrix4; view: Matrix4 } | null = null;
        const renderer = {
            coordinateSystem: WebGPUCoordinateSystem, autoClear: true,
            getDrawingBufferSize: (v: Vector2) => v.set(400, 200),
            getRenderTarget: () => null, getMRT: () => null, setMRT: () => {}, setRenderTarget: () => {}, clear: () => {},
            render: (_s: Scene, vc: PerspectiveCamera) => { seen = { proj: vc.projectionMatrix.clone(), view: vc.matrixWorldInverse.clone() }; },
        };
        refl.reflector.updateBefore({ scene: new Scene(), camera: cam, renderer, material: { visible: true } });
        return seen!;
    }
    const clipOf = (proj: Matrix4, view: Matrix4) => (x: number, y: number, z: number) =>
        new Vector4(x, y, z, 1).applyMatrix4(view).applyMatrix4(proj);

    it("forward depth: the same projection as three's reflector (Lengyel's oblique clip at the water)", () => {
        const { proj, view } = threeMirror(camera(false));
        const mine = mirrorProjection(camera(false).projectionMatrix, view, WATER, false);
        mine.elements.forEach((v, k) => expect(v).toBeCloseTo(proj.elements[k], 9));
    });
    it('reversed depth: the water still clips the mirror — what lies below is cut, what lies above kept', () => {
        const { view } = threeMirror(camera(true));
        const clip = clipOf(mirrorProjection(camera(true).projectionMatrix, view, WATER, true), view);
        const inside = (c: Vector4) => c.z >= 0 && c.z <= c.w;
        expect(inside(clip(0, 0.5, -40))).toBe(true);
        expect(inside(clip(0, -0.5, -40))).toBe(false);
    });
    it('reversed depth: the depth stays reversed — of a near and a far mirrored point, the near one is larger', () => {
        const { view } = threeMirror(camera(true));
        const clip = clipOf(mirrorProjection(camera(true).projectionMatrix, view, WATER, true), view);
        const d = (c: Vector4) => c.z / c.w;
        const near = clip(0, 1, -30), far = clip(0, 20, -600);
        expect(d(near)).toBeGreaterThan(d(far));
        expect(d(far)).toBeGreaterThan(0);
        expect(d(near)).toBeLessThan(1);
    });
    it("three's reflector alone gets a reversed camera wrong (why the hook exists)", () => {
        const { proj, view } = threeMirror(camera(true));
        const d = (c: Vector4) => c.z / c.w;
        expect(d(clipOf(proj, view)(0, 20, -600))).toBeLessThan(0);
    });
    it("the scene hook gives the mirror camera that projection under reversed depth, keeps the scene's own hook, and is removed on dispose", () => {
        const scene = new Scene();
        const own = vi.fn();
        scene.onBeforeRender = own;
        const r = createWaterReflection(scene);
        const cam = camera(true);
        const mirror = r.track(cam);
        mirror.position.set(0, -3, 0);
        mirror.lookAt(0, -2, -50);
        mirror.updateMatrixWorld();
        (mirror as unknown as { _reversedDepth: boolean })._reversedDepth = true;
        const renderer = { reversedDepthBuffer: true } as never;
        // three's renderer calls it with (renderer, scene, camera, renderTarget).
        const fire = (cam: Camera) => (scene.onBeforeRender as (...a: unknown[]) => void)(renderer, scene, cam, null);
        fire(mirror);
        const want = mirrorProjection(cam.projectionMatrix, mirror.matrixWorldInverse, WATER, true);
        mirror.projectionMatrix.elements.forEach((v, k) => expect(v).toBeCloseTo(want.elements[k], 9));
        expect(own).toHaveBeenCalledTimes(1);
        const before = cam.projectionMatrix.clone();
        fire(cam);
        expect(cam.projectionMatrix.equals(before)).toBe(true);
        r.dispose();
        expect(scene.onBeforeRender).toBe(own);
    });
});
