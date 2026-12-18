// The seabed at a chosen depth under the boat: a 400 m square snapped to 10 m (no swimming),
// procedural sand / algae / rock patches blended softly, caustics projected along the sun (ridged
// noise lines, strength by sea state and sun height), the downwelling light attenuated by the water type,
// faded to the water's body colour at its edge. The water's refraction prepass sees it.
// The patches depend on the world position only: baked into a texture over a 600 m window that moves in
// 100 m steps (re-baked as the boat crosses one), instead of 7 noise octaves per pixel every frame.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { LinearFilter, LinearMipmapLinearFilter, Mesh, PlaneGeometry, Vector2, Vector3 } from 'three';
import { MeshStandardNodeMaterial, NodeMaterial, QuadMesh, RenderTarget, type Texture, type WebGPURenderer } from 'three/webgpu';
import { Fn, abs, distance, exp, max, mix, mx_fractal_noise_float, positionWorld, screenCoordinate, sin, smoothstep, sqrt, texture, time, uniform, vec3, vec4 } from 'three/tsl';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';
import { optics } from './waterHooks';
import { CAUSTIC_SHARPNESS_SEABED, causticPattern } from './caustics';

export const SEABED_SIZE = 400;
const SIZE = SEABED_SIZE;
const CELL = 10;
export const snapToCell = (v: number, cell: number): number => Math.round(v / cell) * cell + 0;
/** The bake: a window holding the seabed square wherever it is snapped (centres ≤ 55 m apart). */
export const BAKE_WINDOW = 600;
export const BAKE_STEP = 100;
const BAKE_TEXELS = 2048;                                  // 0.29 m: the finest octave (1.7 m) over 5.7 texels
/** The bake window's corner (−x, −z) for the boat at (x, z). */
export const bakeWindowOrigin = (x: number, z: number): [number, number] =>
    [snapToCell(x, BAKE_STEP) - BAKE_WINDOW / 2, snapToCell(z, BAKE_STEP) - BAKE_WINDOW / 2];
/** Caustic strength 0…1 from the significant wave height (m) and the sun's world y. */
export const causticStrength = (seaHeightM: number, sunY: number): number =>
    sunY < 0.05 ? 0 : Math.min(1, 0.35 + seaHeightM * 1.5) * Math.min(1, (sunY - 0.05) / 0.25);

export const seabedUniforms = {
    depth: uniform(8),
    center: uniform(new Vector2()),
    caustics: uniform(0),
    sunDir: uniform(new Vector3(0, 1, 0)),
    /** The baked window's corner (x, z). */
    bakeOrigin: uniform(new Vector2()),
};

/** The static colour at a world point (x, z): sand ripples, algae and rock patches. */
const seabedBase = Fn(([p]: [any]) => {
    const patches = mx_fractal_noise_float(vec3(p.mul(0.03), 0), 4, 2, 0.5);
    const detail = mx_fractal_noise_float(vec3(p.mul(0.15), 1.7), 3, 2, 0.5);
    const sand = vec3(0.55, 0.48, 0.34).mul(sin(p.x.mul(2.1).add(p.y.mul(0.7)).add(detail.mul(3))).mul(0.08).add(1));
    const algae = vec3(0.10, 0.15, 0.06);
    const rock = vec3(0.18, 0.17, 0.15);
    const algaeMask = smoothstep(0.05, 0.35, patches);
    const rockMask = smoothstep(0.3, 0.6, detail).mul(smoothstep(0.2, -0.2, patches));
    return mix(mix(sand, algae, algaeMask), rock, rockMask);
});

/** Writes √colour (8-bit: the dark algae keep their precision) for the window at bakeOrigin. */
function createBakeMaterial(): NodeMaterial {
    const m = new NodeMaterial();
    m.name = 'SeabedBake';
    m.fragmentNode = Fn(() => {
        const p = seabedUniforms.bakeOrigin.add(screenCoordinate.xy.div(BAKE_TEXELS).mul(BAKE_WINDOW));
        return vec4(sqrt(seabedBase(p)), 1);
    })();
    return m;
}

function createMaterial(baked: Texture): MeshStandardNodeMaterial {
    const m = new MeshStandardNodeMaterial({ roughness: 1, metalness: 0 });
    m.name = 'Seabed';
    m.receivedShadowNode = cloudReceivedShadow;
    const u = seabedUniforms;
    m.colorNode = Fn(() => {
        const p: any = positionWorld.xz;
        const enc = texture(baked, p.sub(u.bakeOrigin).div(BAKE_WINDOW)).rgb;
        const base = enc.mul(enc);
        // Caustics projected along the sun from the surface to this depth.
        const sun: any = u.sunDir;
        const q = p.sub(sun.xz.div(max(sun.y, 0.2)).mul(u.depth));
        // Ridged noise: thin bright lines where the noise crosses zero, the network look of
        // caustics; two drifting layers at different scales (shared: effects/caustics.ts).
        const caustic = causticPattern(q, time, CAUSTIC_SHARPNESS_SEABED).mul(u.caustics);
        // Downwelling light through the water column (slant path along the sun).
        const down = exp(vec3(optics.sigma).mul(u.depth.div(max(abs(sun.y), 0.2))).negate());
        const lit = base.mul(down).mul(caustic.mul(1.5).add(1));
        const edge = smoothstep(SIZE * 0.35, SIZE * 0.5, distance(p, u.center));
        return mix(lit, vec3(optics.body as any), edge);
    })();
    return m;
}

export class Seabed {
    readonly mesh: Mesh;
    /** The baked colour (seabedBase over the window at seabedUniforms.bakeOrigin). */
    readonly baked = new RenderTarget(BAKE_TEXELS, BAKE_TEXELS, { depthBuffer: false, generateMipmaps: true, minFilter: LinearMipmapLinearFilter, magFilter: LinearFilter });
    private readonly bakeMaterial = createBakeMaterial();
    private readonly bakeQuad = new QuadMesh(this.bakeMaterial);
    private bakedFor: string | null = null;

    constructor() {
        const g = new PlaneGeometry(SIZE, SIZE, 1, 1);
        g.rotateX(-Math.PI / 2);
        this.baked.texture.name = 'SeabedBake';
        this.mesh = new Mesh(g, createMaterial(this.baked.texture));
        this.mesh.receiveShadow = true;
        this.mesh.name = 'Seabed';
    }

    /** renderer: bakes the window the boat is in when it changes (and the seabed shows). */
    update({ x, z, depthM, visible, seaHeightM, sunDir, renderer }: { x: number; z: number; depthM: number; visible: boolean; seaHeightM: number; sunDir: Vector3; renderer?: WebGPURenderer }): void {
        this.mesh.visible = visible;
        const [ox, oz] = bakeWindowOrigin(x, z);
        if (renderer && visible && this.bakedFor !== `${ox},${oz}`) this.bake(renderer, ox, oz);
        this.mesh.position.set(snapToCell(x, CELL), -depthM, snapToCell(z, CELL));
        seabedUniforms.depth.value = depthM;
        seabedUniforms.center.value.set(x, z);
        seabedUniforms.sunDir.value.copy(sunDir);
        seabedUniforms.caustics.value = causticStrength(seaHeightM, sunDir.y);
    }

    private bake(renderer: WebGPURenderer, ox: number, oz: number): void {
        seabedUniforms.bakeOrigin.value.set(ox, oz);
        const previous = renderer.getRenderTarget();
        renderer.setRenderTarget(this.baked);
        this.bakeQuad.render(renderer);
        renderer.setRenderTarget(previous);
        this.bakedFor = `${ox},${oz}`;
    }

    dispose(): void {
        this.mesh.removeFromParent();
        this.mesh.geometry.dispose();
        this.baked.dispose();
        this.bakeMaterial.dispose();
        (this.mesh.material as MeshStandardNodeMaterial).dispose();
    }
}
