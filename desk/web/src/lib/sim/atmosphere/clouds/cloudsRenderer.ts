// Runs the takram clouds each frame, before the render stage: beer shadow maps (near and far, the
// materials read both), the quarter-res march (colour, depth/velocity, shadow length) and the
// temporal resolve into the history (two alternating targets, history.ts) the composite and the aerial perspective read (the march
// stops at the occluder — the terrain — whose depth is rendered first at the march's resolution); the
// clouds' environment cube on its schedule. Wind moves the shape and weather textures. Materials are
// built per quality level on first use and cached; the runtime keeps one renderer per session
// (deactivate, not dispose, on a sky switch).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DepthTexture, HalfFloatType, Matrix4, Vector2, Vector3, type Camera, type Object3D, type PerspectiveCamera, type Texture } from 'three';
import { QuadMesh, RenderTarget, RendererUtils, type NodeMaterial, type WebGPURenderer } from 'three/webgpu';
import { texture, texture3D } from 'three/tsl';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import { takramFarShadowTarget, takramShadow, takramShadowTarget, type MapFrame } from '$lib/sim/clouds/shadowSample';
import type { CloudTextures } from './assets';
import { cloudsEnabled, layerUniformValues, presetLayers, type CloudsSettings, type LayerUniformValues } from './layers';
import { ENVIRONMENT_QUALITY, cloudsQuality } from './quality';
import { bayerJitter, bayerSubpixel, jitterFrame } from './temporal';
import { cascadeFrame, shadowModeFor, shadowRenderDue } from './shadowFrame';
import { EnvironmentCycle, SUN_ANGLE_RAD, environmentDue, refreshDuringFade } from './schedule';
import { weatherUvDelta } from './globeUv';
import { cloudsUniforms, createMedia, setLayerUniforms, type CloudTextureNodes } from './media';
import { createCascadeUniforms, createShadowMaterial, createShadowSampler, type CascadeUniforms } from './shadowPass';
import { createCloudsMaterial, createPassUniforms } from './cloudsPass';
import { createResolveMaterial } from './resolvePass';
import { createCloudMarch, type ShadowSampler } from './march';
import { createComposite, shadowLengthNode } from './composite';
import { ResolveHistory } from './history';
import { everyNth } from '$lib/sim/frameCadence';
import { CloudsEnvironment } from './environment';

const NEAR_EXTENT = 6000;
const FAR_EXTENT = 60000;

interface Materials { clouds: NodeMaterial; resolve: NodeMaterial; shadowNear: NodeMaterial; shadowFar: NodeMaterial }

export class CloudsRenderer {
    private readonly quad = new QuadMesh(undefined as never);
    private readonly low = new RenderTarget(1, 1, { count: 3, type: HalfFloatType, depthBuffer: false });
    /** The temporal resolve's two alternating targets (history.ts). */
    private readonly history = new ResolveHistory();
    /** The occluder's (terrain's) depth at the march's resolution. */
    private readonly occluderTarget = new RenderTarget(1, 1, { depthTexture: new DepthTexture(1, 1) });
    private occluder: Object3D | null = null;
    /** The occluder's depth every 2nd frame (its ~90 terrain draws were ≈ 2 ms of a frame's CPU), held
     *  between; redrawn at once when it reappears or the target is resized (frameCadence.ts). */
    private readonly occluderDue = everyNth(2, 1);
    private occluderStale = true;
    private readonly textures: CloudTextures;
    private readonly nodes: CloudTextureNodes;
    private readonly pass = createPassUniforms(this.occluderTarget.depthTexture!);
    private readonly near: CascadeUniforms = createCascadeUniforms();
    private readonly far: CascadeUniforms = createCascadeUniforms();
    private readonly materials = new Map<QualityLevel, Materials>();
    private readonly shadowSamplers = new Map<number, ShadowSampler>();
    private environment: CloudsEnvironment | null = null;
    private settings: CloudsSettings | null = null;
    private layers: LayerUniformValues = layerUniformValues(presetLayers('clear'));
    private frame = 0;
    private fresh = true;
    private envSince = Infinity;
    private envForce = true;
    private readonly envSun = new Vector3();
    private readonly envCycle = new EnvironmentCycle();
    /** The last rendered shadow maps (for 'hold'): sun, preset, map size. */
    private held: { sun: Vector3; preset: string; mapSize: number } | null = null;
    private shadowFrames = 0;
    private state: any = undefined;
    private readonly size = new Vector2();
    private readonly prevViewProjection = new Matrix4();
    private readonly camWorld = new Vector3();
    private readonly camECEF = new Vector3();
    private readonly windECEF = new Vector3();
    private readonly scratch = new Vector3();
    private readonly compositeFn: ReturnType<typeof createComposite>;

    constructor(private readonly ctx: any, textures: CloudTextures) {
        this.textures = textures;
        this.nodes = {
            shape: texture3D(textures.shape),
            shapeDetail: texture3D(textures.shapeDetail),
            localWeather: texture(textures.localWeather),
            turbulence: texture(textures.turbulence),
            stbn: textures.stbn ? texture3D(textures.stbn) : null,
        };
        this.low.textures[0].name = 'TakramClouds.color';
        this.low.textures[1].name = 'TakramClouds.depthVelocity';
        this.low.textures[2].name = 'TakramClouds.shadowLength';
        // Aux attachments stay RGBA like the others: narrowing them to R / RG (tried, for the history
        // copy's bandwidth) left invalid shadow lengths in the history — black sky patches.
        this.compositeFn = createComposite(ctx, this.pass, this.history.latest);
        // takram computes its LUTs asynchronously: re-render the environment when they change.
        ctx.lutNode?.addEventListener?.('update', () => {
            this.envForce = true;
        });
    }

    /** Whether the clouds draw (settings given, preset not clear, not deactivated). */
    get active(): boolean {
        return this.settings !== null && cloudsEnabled(this.settings.preset);
    }

    setSettings(s: CloudsSettings): void {
        if (this.settings?.preset !== s.preset) {
            this.layers = layerUniformValues(presetLayers(s.preset));
            setLayerUniforms(this.layers);
            this.fresh = true;
            this.envForce = true;
        }
        cloudsUniforms.coverage.value = s.coverage;
        this.settings = s;
    }

    /** Sky switched away: stop drawing, keep textures, targets and materials for the next mount. */
    deactivate(): void {
        this.settings = null;
        takramShadow.enabled.value = 0;
        this.fresh = true;
        this.envForce = true;
    }

    /** Opaque geometry the clouds stop at (the terrain), or null. */
    setOccluder(o: Object3D | null): void {
        this.occluder = o;
    }

    private occluderActive(): boolean {
        return this.occluder?.visible === true;
    }

    /** The environment (sky + clouds, PMREM) for scene.environmentNode. */
    get environmentNode(): any {
        return this.environmentFor().node;
    }

    /** Its current cube texture, the previous one and the fade between them (the underwater view samples
     *  them through the surface, crossfading at each refresh). */
    get environmentTexture(): Texture {
        return this.environmentFor().texture;
    }
    get environmentPrevious(): Texture {
        return this.environmentFor().previous;
    }
    get environmentFade(): number {
        return this.environmentFor().fade;
    }

    /** The clouds (+ haze) over the aerial-perspective colour; sceneDepth: this frame's depth. */
    composite(color: any, sceneDepth: Texture): any {
        return this.compositeFn(color, sceneDepth);
    }

    /** The resolved shadow length for takram's aerial perspective / sky. */
    shadowLength(): any {
        return shadowLengthNode(this.ctx, this.history.latest);
    }

    private samplerFor(pcfSamples: number): ShadowSampler {
        let s = this.shadowSamplers.get(pcfSamples);
        if (!s) {
            s = createShadowSampler(
                this.ctx,
                { map: texture(takramShadowTarget.texture), c: this.near },
                { map: texture(takramFarShadowTarget.texture), c: this.far },
                this.pass.ecefToWorld,
                this.pass.shadowTexel,
                pcfSamples,
            );
            this.shadowSamplers.set(pcfSamples, s);
        }
        return s;
    }

    private environmentFor(): CloudsEnvironment {
        if (!this.environment) {
            const q = ENVIRONMENT_QUALITY;
            const media = createMedia(this.nodes, { shapeDetail: false, turbulence: false, shadowMask: false });
            this.environment = new CloudsEnvironment(this.ctx, createCloudMarch(this.ctx, media, this.samplerFor(q.shadowSampleCount), q));
        }
        return this.environment;
    }

    private materialsFor(level: QualityLevel): Materials {
        let m = this.materials.get(level);
        if (m) return m;
        const q = cloudsQuality(level);
        const shadowMedia = createMedia(this.nodes, { shapeDetail: false, turbulence: false, shadowMask: true });
        const media = createMedia(this.nodes, { shapeDetail: q.shapeDetail, turbulence: q.turbulence, shadowMask: false });
        m = {
            clouds: createCloudsMaterial(this.ctx, createCloudMarch(this.ctx, media, this.samplerFor(q.shadowSampleCount), q), this.pass, this.nodes.stbn),
            resolve: createResolveMaterial(this.pass, this.low, this.history.prev),
            shadowNear: createShadowMaterial(this.ctx, shadowMedia, q.shadow, this.near, 0),
            shadowFar: createShadowMaterial(this.ctx, shadowMedia, q.shadow, this.far, 1),
        };
        this.materials.set(level, m);
        return m;
    }

    update(renderer: WebGPURenderer, camera: Camera, sunWorld: Vector3, dt: number): void {
        // This stage runs before three's render refreshes the camera (orbit / rig move it in place).
        camera.updateMatrixWorld();
        const s = this.settings;
        if (!s) return;
        const on = cloudsEnabled(s.preset);
        const env = this.environmentFor();
        env.clouds.value = on ? 1 : 0;
        const cam = camera as PerspectiveCamera;
        const q = cloudsQuality(s.quality);

        renderer.getDrawingBufferSize(this.size);
        const w = Math.max(1, this.size.x);
        const h = Math.max(1, this.size.y);
        this.resizeTargets(renderer, w, h);
        if (takramShadowTarget.width !== q.shadow.mapSize) {
            takramShadowTarget.setSize(q.shadow.mapSize, q.shadow.mapSize);
            takramFarShadowTarget.setSize(q.shadow.mapSize, q.shadow.mapSize);
        }

        // Wind: the textures move with the wind at the camera.
        const frameMatrix: Matrix4 = this.ctx.matrixWorldToECEF.value;
        const u = cloudsUniforms;
        this.windECEF.fromArray(s.windDirWorld).transformDirection(frameMatrix).multiplyScalar(s.windSpeed);
        u.shapeOffset.value.sub(this.scratch.copy(this.windECEF).multiply(u.shapeRepeat.value).multiplyScalar(dt));
        u.shapeDetailOffset.value.sub(this.scratch.copy(this.windECEF).multiply(u.shapeDetailRepeat.value).multiplyScalar(dt));
        cam.getWorldPosition(this.camWorld);
        this.camECEF.copy(this.camWorld).applyMatrix4(frameMatrix).add(this.ctx.altitudeCorrectionECEF.value);
        const [du, dv] = weatherUvDelta(this.camECEF, this.windECEF, dt);
        u.localWeatherOffset.value.x -= du * u.localWeatherRepeat.value.x;
        u.localWeatherOffset.value.y -= dv * u.localWeatherRepeat.value.y;
        this.pass.ecefToWorld.value.copy(frameMatrix).invert();

        this.state = RendererUtils.resetRendererState(renderer, this.state);
        try {
            if (on) this.renderShadows(renderer, sunWorld, q, this.materialsFor(s.quality));
            else takramShadow.enabled.value = 0;
            this.envSince += dt;
            const sunAngle = this.envSun.lengthSq() > 0 ? this.envSun.angleTo(sunWorld) : Math.PI;
            env.advance(dt);
            // Mid-fade (the underwater view crossfades the cubes) the drift refresh waits — it would render into
            // the cube faded from; a forced one or a sun move finishes the fade and goes.
            let due = environmentDue(this.envSince, sunAngle, this.envForce, on);
            if (due && env.fading) {
                if (refreshDuringFade({ drift: true, forced: this.envForce, sunMoved: sunAngle > SUN_ANGLE_RAD }) === 'finish') env.finishFade();
                else due = false;
            }
            if (due) {
                this.envSince = 0;
                this.envForce = false;
                this.envSun.copy(sunWorld);
            }
            env.renderFaces(renderer, this.envCycle.next(due));
            if (on) this.renderClouds(renderer, cam, this.materialsFor(s.quality), w, h);
        } finally {
            RendererUtils.restoreRendererState(renderer, this.state);
        }
        if (!on) {
            this.fresh = true;
            return;
        }
        this.prevViewProjection.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
        this.frame = jitterFrame(this.frame + 1);
        this.fresh = false;
    }

    /** The targets follow the drawing buffer (false: unchanged). three reallocates a render target's GPU
     *  textures on setSize only once it renders into it; the history target read first after a resize has
     *  not been (black blotches in the sky when a smaller canvas resolved against a misregistered history,
     *  back when it was a copy destination): initRenderTarget reallocates both at the new size. */
    resizeTargets(renderer: WebGPURenderer, w: number, h: number): boolean {
        const [a] = this.history.targets;
        if (w === a.width && h === a.height) return false;
        this.history.setSize(w, h);
        for (const t of this.history.targets) renderer.initRenderTarget(t);
        this.low.setSize(Math.ceil(w / 4), Math.ceil(h / 4));
        this.occluderTarget.setSize(Math.ceil(w / 4), Math.ceil(h / 4));
        this.occluderStale = true;
        this.fresh = true;
        return true;
    }

    private renderShadows(renderer: WebGPURenderer, sunWorld: Vector3, q: ReturnType<typeof cloudsQuality>, m: Materials): void {
        const u = cloudsUniforms;
        const preset = this.settings?.preset ?? 'clear';
        const held = this.held && {
            sunAngleRad: this.held.sun.angleTo(sunWorld),
            sameLayers: this.held.preset === preset,
            sameSize: this.held.mapSize === q.shadow.mapSize && takramShadowTarget.width === q.shadow.mapSize,
        };
        const mode = this.layers.shadowTopHeight > 0 ? shadowModeFor(sunWorld.y, held) : 'off';
        u.shadowTopHeight.value = mode === 'off' ? 0 : this.layers.shadowTopHeight;
        // 'hold' keeps the last maps for the clouds and the materials (no pop at the horizon).
        takramShadow.enabled.value = mode === 'off' ? 0 : 1;
        if (mode !== 'render') return;
        if (!shadowRenderDue(++this.shadowFrames, held)) return;   // the last maps, and the frames they were drawn for
        this.shadowFrames = 0;
        this.held = { sun: sunWorld.clone(), preset, mapSize: q.shadow.mapSize };
        this.pass.shadowTexel.value = 1 / q.shadow.mapSize;
        const cascades: [CascadeUniforms, RenderTarget, NodeMaterial, number, MapFrame][] = [
            [this.near, takramShadowTarget, m.shadowNear, NEAR_EXTENT, takramShadow.near],
            [this.far, takramFarShadowTarget, m.shadowFar, FAR_EXTENT, takramShadow.far],
        ];
        for (const [c, target, material, extent, shared] of cascades) {
            const f = cascadeFrame(sunWorld, this.camWorld, extent, q.shadow.mapSize, this.layers.shadowTopHeight);
            c.centre.value.copy(f.centre);
            c.right.value.copy(f.right);
            c.up.value.copy(f.up);
            c.halfExtent.value = f.halfExtent;
            c.rayStart.value = f.rayStart;
            c.sunWorld.value.copy(sunWorld).normalize();
            shared.centre.value.copy(f.centre);
            shared.right.value.copy(f.right);
            shared.up.value.copy(f.up);
            shared.halfExtent.value = f.halfExtent;
            renderer.setRenderTarget(target);
            this.quad.material = material;
            this.quad.render(renderer);
        }
    }

    private renderClouds(renderer: WebGPURenderer, cam: PerspectiveCamera, m: Materials, w: number, h: number): void {
        const [jx, jy] = bayerJitter(this.frame);
        const [sx, sy] = bayerSubpixel(this.frame);
        const p = this.pass;
        p.fullResolution.value.set(w, h);
        p.lowResolution.value.set(this.low.width, this.low.height);
        p.jitter.value.set(jx, jy);
        p.currentSub.value.set(sx, sy);
        p.frame.value = this.frame;
        p.inverseProjection.value.copy(cam.projectionMatrixInverse);
        p.cameraWorld.value.copy(cam.matrixWorld);
        if (this.fresh) this.prevViewProjection.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
        p.prevViewProjection.value.copy(this.prevViewProjection);
        p.historyValid.value = this.fresh ? 0 : 1;
        const occluded = this.occluderActive();
        p.occluded.value = occluded ? 1 : 0;
        if (!occluded) this.occluderStale = true;
        else if (this.occluderDue() || this.occluderStale) {
            renderer.setRenderTarget(this.occluderTarget);
            renderer.render(this.occluder!, cam);
            this.occluderStale = false;
        }
        renderer.setRenderTarget(this.low);
        this.quad.material = m.clouds;
        this.quad.render(renderer);
        renderer.setRenderTarget(this.history.begin());
        this.quad.material = m.resolve;
        this.quad.render(renderer);
        this.history.end();
    }

    dispose(): void {
        this.deactivate();
        this.low.dispose();
        this.history.dispose();
        this.occluderTarget.dispose();
        for (const m of this.materials.values()) for (const mat of Object.values(m)) mat.dispose();
        this.materials.clear();
        this.environment?.dispose();
        this.quad.dispose?.();
        for (const t of Object.values(this.textures)) t.dispose();
    }
}
