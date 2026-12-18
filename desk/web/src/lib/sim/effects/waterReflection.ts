// The water's mirror (spec 2026-09-27-scene-polish-design.md): three's planar reflector restricted to
// the terrain's and the vessel's layers (its virtual camera sees TERRAIN_LAYER and VESSEL_LAYER; the
// sun and moon are enabled on them too), at half resolution with depth. The terrain hazes itself for
// this camera (terrain/material.ts); for a water fragment it gives the mirrored radiance and a mask
// (1 where the terrain or the boat is mirrored). The water's environment node (mirrorEnvironment)
// swaps the scene environment's radiance for it under the mask, so three's lighting keeps its
// Fresnel and roughness. Under the reversed depth buffer (depthBuffer.ts) three's oblique mirror
// projection is wrong (it assumes forward depth): a scene hook re-derives it (mirrorProjection) for the
// mirror camera's render, and the mirror's depth is float.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { FloatType, Layers, Matrix4, Plane, Vector3, Vector4, type Camera, type Light, type Object3D, type PerspectiveCamera, type Scene } from 'three';
import { Node } from 'three/webgpu';
import { float, mix, normalWorld, reflector, screenUV, uniform, vec3 } from 'three/tsl';
import { TERRAIN_LAYER, VESSEL_LAYER } from '$lib/sim/layers';
import { REVERSED_DEPTH, isFarDepth } from '$lib/sim/depthBuffer';
import { holdSky, restoreSky, type HeldSky } from './skylessRender';
import { everyNth, throttleUpdateBefore } from '$lib/sim/frameCadence';

type N = any;

/** How much of the mirror replaces the sky's reflection where something is mirrored: a perfect mirror
 *  (1) read too strong — the waves' facets mix sky into a real reflection and lower its contrast. */
export const MIRROR_STRENGTH = 0.6;
/** The Graphics panel's reflection-strength slider (session). */
export const mirrorStrength = uniform(MIRROR_STRENGTH);
export const setMirrorStrength = (v: number): void => { mirrorStrength.value = Math.min(1, Math.max(0, v)); };

/** The layers the mirror camera sees: the terrain and the vessel (not layer 0: the water, the spray). */
export function mirrorLayers(): Layers {
    const l = new Layers();
    l.set(TERRAIN_LAYER);
    l.enable(VESSEL_LAYER);
    return l;
}
const MIRROR_MASK = mirrorLayers().mask;

/** A sun / moon light for the mirror pass: it lights the mirrored layers, and its shadow camera sees
 *  every layer — with only layer 0, three's ShadowNode adopts the viewing camera's mask, so the mirror
 *  camera's would stick and drop the boat from the shadow map. */
export function lightMirrorLayers(light: Light & { shadow?: { camera: Camera } }): void {
    light.layers.enable(TERRAIN_LAYER);
    light.layers.enable(VESSEL_LAYER);
    light.shadow?.camera.layers.enableAll();
}

// z' = w − z on a WebGPU projection's depth row: between forward and reversed depth (both in [0, 1]).
function flipDepth(m: Matrix4): void {
    const e = m.elements;
    e[2] = e[3] - e[2];
    e[6] = e[7] - e[6];
    e[10] = e[11] - e[10];
    e[14] = e[15] - e[14];
}

const viewPlane = new Plane();
const clip = new Vector4();
const q = new Vector4();
/** The mirror camera's projection: the camera's with its near plane on the water (Lengyel's oblique clip,
 *  as three's ReflectorNode builds it for WebGPU's forward depth); a reversed one is taken to forward
 *  depth for the clip and reversed again. mirrorView: the mirror camera's world → view matrix. */
export function mirrorProjection(cameraProjection: Matrix4, mirrorView: Matrix4, waterWorld: Plane, reversed: boolean, out = new Matrix4()): Matrix4 {
    out.copy(cameraProjection);
    if (reversed) flipDepth(out);
    viewPlane.copy(waterWorld).applyMatrix4(mirrorView);
    clip.set(viewPlane.normal.x, viewPlane.normal.y, viewPlane.normal.z, viewPlane.constant);
    const e = out.elements;
    q.set((Math.sign(clip.x) + e[8]) / e[0], (Math.sign(clip.y) + e[9]) / e[5], -1, (1 + e[10]) / e[14]);
    clip.multiplyScalar(1 / clip.dot(q));
    e[2] = clip.x;
    e[6] = clip.y;
    e[10] = clip.z;
    e[14] = clip.w;
    if (reversed) flipDepth(out);
    return out;
}

export interface WaterReflection {
    /** Reflector plane (normal +y at the water level), in the scene. */
    readonly target: Object3D;
    /** Keeps the virtual camera of `camera` on the mirrored layers (call per frame); returns it. */
    track(camera: Camera): Camera;
    /** For the water fragment, with a screen-space distortion (ripples): radiance and mask. */
    sample(distortion: N): { radiance: N; mask: N };
    dispose(): void;
}

export function createWaterReflection(scene: Scene): WaterReflection {
    const refl: N = reflector({ resolutionScale: 0.5, depth: true, bounces: false });
    // Rendered every 2nd frame (its terrain + boat draws were ≈ 2.7 ms of a frame's CPU on a large screen),
    // the last mirror sampled between (frameCadence.ts).
    throttleUpdateBefore(refl.reflector, everyNth(2));
    refl.target.rotateX(-Math.PI / 2);
    refl.target.updateMatrixWorld();
    scene.add(refl.target);
    const depthNode: N = refl.getDepthNode();
    let viewer: PerspectiveCamera | null = null;
    let mirror: Camera | null = null;
    const water = new Plane();
    const normal = new Vector3();
    const point = new Vector3();
    // three calls scene.onBeforeRender after setting a camera up and before reading its projection, for
    // the mirror's render too: under reversed depth the reflector's projection is replaced there.
    const own = scene.onBeforeRender;
    // The mirror draws without the sky (skylessRender.ts): held here, put back after its render.
    let heldSky: HeldSky | null = null;
    const hook = function (this: Scene, ...args: Parameters<Scene['onBeforeRender']>) {
        own.apply(this, args);
        const camera = args[2];
        if (camera === mirror && !heldSky) heldSky = holdSky(this as never);
        if (!viewer || camera !== mirror || !(camera as PerspectiveCamera).reversedDepth) return;
        normal.set(0, 0, 1).transformDirection(refl.target.matrixWorld);
        water.setFromNormalAndCoplanarPoint(normal, point.setFromMatrixPosition(refl.target.matrixWorld));
        mirrorProjection(viewer.projectionMatrix, camera.matrixWorldInverse, water, true, camera.projectionMatrix);
        camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
    };
    scene.onBeforeRender = hook;
    const ownAfter = scene.onAfterRender;
    const afterHook = function (this: Scene, ...args: Parameters<Scene['onAfterRender']>) {
        if (heldSky && args[2] === mirror) {
            restoreSky(this as never, heldSky);
            heldSky = null;
        }
        ownAfter.apply(this, args);
    };
    scene.onAfterRender = afterHook;
    return {
        target: refl.target,
        track(camera) {
            viewer = camera as PerspectiveCamera;
            mirror = refl.reflector.getVirtualCamera(camera);
            mirror!.layers.mask = MIRROR_MASK;
            // Float depth for the reversed buffer's precision, before the mirror's first render.
            const rt: N = refl.reflector.getRenderTarget(mirror);
            if (REVERSED_DEPTH && rt.depthTexture && rt.depthTexture.type !== FloatType) rt.depthTexture.type = FloatType;
            return mirror!;
        },
        sample(distortion) {
            // Not cloned: the reflector updates these very nodes' textures each frame.
            const uv: N = screenUV.flipX().add(distortion);
            refl.uvNode = uv;
            depthNode.uvNode = uv;
            return { radiance: vec3(refl.rgb), mask: float(isFarDepth(depthNode.x).not()).mul(mirrorStrength) };
        },
        dispose() {
            if (scene.onBeforeRender === hook) scene.onBeforeRender = own;
            if (scene.onAfterRender === afterHook) scene.onAfterRender = ownAfter;
            if (heldSky) { restoreSky(scene as never, heldSky); heldSky = null; }
            refl.target.removeFromParent();
            refl.dispose();
        },
    };
}

// Ripples shift the mirrored image by their slope (screen uv per unit of normal tilt): 0.12 breaks the
// near boat up with the waves (0.05, tuned for the distant terrain, left it a clean mirror image).
const DISTORTION = 0.12;

/** material.envNode for the water: the scene's environment, its radiance (not the irradiance) mixed
 *  towards the mirrored terrain and boat. Built per lighting context: EnvironmentNode isolates the radiance
 *  and irradiance builds, and gives the irradiance context the world normal as its uv. */
class MirrorEnvironmentNode extends Node {
    static get type(): string {
        return 'MirrorEnvironmentNode';
    }

    constructor(private readonly reflection: WaterReflection) {
        super('vec3');
    }

    setup(builder: N): N {
        const env: N = builder.scene?.environmentNode ?? null;
        if (!env) return vec3(0);
        if (builder.context.getUV?.() === normalWorld) return env;   // irradiance
        const s = this.reflection.sample(normalWorld.xz.mul(DISTORTION));
        return mix(vec3(env), s.radiance, s.mask);
    }
}

export const mirrorEnvironment = (r: WaterReflection): N => new MirrorEnvironmentNode(r);
