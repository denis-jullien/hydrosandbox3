// The clouds in the environment (ambient light and reflections): takram's SkyEnvironmentNode,
// with the clouds. Each cube texel shows takram's sky (sun, moon, stars off) behind a low-quality
// march of the same clouds along its direction; three's PMREM filters it. Re-rendered by the clouds
// renderer on its schedule into a second buffer, swapped in when complete (schedule.ts EnvironmentBuffers):
// the underwater view crossfades from the previous one. The clouds term is off while the preset is clear.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { CubeCamera, HalfFloatType, Mesh, RGBAFormat, WebGLCubeRenderTarget as CubeRenderTarget } from 'three';
import { NodeMaterial, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, cameraProjectionMatrixInverse, cameraWorldMatrix, float, interleavedGradientNoise, normalize, pmremTexture,
    positionGeometry, screenCoordinate, uniform, vec3, vec4,
} from 'three/tsl';
import { QuadGeometry } from '@takram/three-geospatial';
import { sky } from '@takram/three-atmosphere/webgpu';
import type { CloudMarch } from './march';
import { EnvironmentBuffers } from './schedule';

type N = any;

export class CloudsEnvironment {
    /** 1: clouds in the environment; 0: sky only (preset clear). */
    readonly clouds = uniform(0);
    readonly node: N;
    private readonly targets: [CubeRenderTarget, CubeRenderTarget];
    private readonly buffers = new EnvironmentBuffers();
    /** The current cube (the PMREM filters it; the underwater view samples it through the surface). */
    get texture(): CubeRenderTarget['texture'] { return this.targets[this.buffers.front].texture; }
    /** The previous cube, while the view fades from it (its share 1 − fade). */
    get previous(): CubeRenderTarget['texture'] { return this.targets[this.buffers.back].texture; }
    /** 0 → 1 over ENV_FADE_S after a fresh cube. */
    get fade(): number { return this.buffers.fade; }
    /** Mid-fade: the next refresh waits (it renders into the buffer faded from). */
    get fading(): boolean { return this.buffers.fading; }
    private readonly cubeCamera: CubeCamera;
    private readonly material = new NodeMaterial();
    private readonly mesh: Mesh;
    private readonly skyNode: N;

    constructor(ctx: N, march: CloudMarch, size = 64) {
        const cube = () => new CubeRenderTarget(size, { depthBuffer: false, type: HalfFloatType, format: RGBAFormat });
        this.targets = [cube(), cube()];
        this.cubeCamera = new CubeCamera(0.1, 1000, this.targets[0]);
        this.mesh = new Mesh(new QuadGeometry(), this.material);
        this.skyNode = sky();
        this.skyNode.showSun = false;
        this.skyNode.showMoon = false;
        this.skyNode.showStars = false;
        this.skyNode.useContextCamera = false;
        this.material.name = 'TakramCloudsEnvironment';
        this.material.vertexNode = vec4(positionGeometry.xy, 0, 1);
        this.material.fragmentNode = Fn(() => {
            const skyColor = vec3(this.skyNode).toVar();
            const out = vec4(skyColor, 1).toVar();
            If(this.clouds.greaterThan(0.5), () => {
                // The cube face camera's ray, like takram's sky node with useContextCamera = false.
                const view: N = cameraProjectionMatrixInverse.mul(vec4(positionGeometry.xy, 1, 1));
                const dirWorld: N = normalize(cameraWorldMatrix.mul(vec4(view.xyz.div(view.w), 0)).xyz);
                const rayDirection: N = normalize(ctx.matrixWorldToECEF.mul(vec4(dirWorld, 0)).xyz).toVar();
                const cameraPosition: N = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
                const r = march({ rayDirection, cameraPosition, jitter: interleavedGradientNoise(screenCoordinate.xy), pcfPhi: float(0) });
                out.assign(vec4(skyColor.mul(r.color.a.oneMinus()).add(r.color.rgb), 1));
            });
            return out;
        })();
        this.node = pmremTexture(this.texture);
    }

    /** Renders the given cube faces (0…5: +x −x +y −y +z −z, as CubeCamera) into the back buffer; after
     *  face 5 it becomes the front and the PMREM is refreshed. The caller restores the renderer state. */
    renderFaces(renderer: WebGPURenderer, faces: readonly number[]): void {
        if (faces.length === 0) return;
        const cube = this.cubeCamera;
        if (cube.parent === null) cube.updateMatrixWorld();
        if (cube.coordinateSystem !== renderer.coordinateSystem) {
            cube.coordinateSystem = renderer.coordinateSystem;
            cube.updateCoordinateSystem();
        }
        const xr = renderer.xr.enabled;
        renderer.xr.enabled = false;
        const back = this.targets[this.buffers.back];
        for (const f of faces) {
            renderer.setRenderTarget(back as never, f);
            renderer.render(this.mesh, cube.children[f] as never);
        }
        renderer.xr.enabled = xr;
        this.buffers.rendered(faces);
        if (faces.includes(5)) {
            this.texture.needsPMREMUpdate = true;
            this.node.value = this.texture;
        }
    }

    /** The fade's clock (every frame). */
    advance(dt: number): void { this.buffers.advance(dt); }
    /** Ends a fade at once. */
    finishFade(): void { this.buffers.finish(); }

    dispose(): void {
        for (const t of this.targets) t.dispose();
        this.material.dispose();
        this.mesh.geometry.dispose();
        this.skyNode.dispose?.();
    }
}
