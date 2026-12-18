<!--
  RenderPipeline — replaces Threlte's auto-render with three's RenderPipeline:
  scene pass (→ N8AO on the vessel → aerial perspective, which paints the sky → takram clouds over the sky → the fluid spray as liquid → bloom) → renderOutput (ACES or
  AgX tone mapping at exposure = slider × curve(elevation) × auto-exposure factor, sRGB) →
  FXAA/SMAA (both need the tone-mapped sRGB image) — or TRAA before the spray instead (the order:
  effects/pipelineOrder.ts). A 64×64 log-luminance copy of the HDR image is
  read back a few times a second for the auto exposure. Runs in Threlte's render
  stage, after the water refraction prepass stage.
-->
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { onDestroy } from 'svelte';
    import { get } from 'svelte/store';
    import { DoubleSide, FloatType, Layers, Matrix4, Vector3, type Camera, type ToneMapping } from 'three';
    import { MeshBasicNodeMaterial, NodeMaterial, QuadMesh, RenderPipeline, RenderTarget, RendererUtils, type WebGPURenderer } from 'three/webgpu';
    import { abs, convertToTexture, float, floatBitsToUint, getViewPosition, log, luminance, max, min, mix, mrt, output, pass, renderOutput, screenUV, select, uint, uniform, uv, vec4, velocity } from 'three/tsl';
    import { traa } from 'three/examples/jsm/tsl/display/TRAANode.js';
    import { pipelineKey, pipelineOrder } from '$lib/sim/effects/pipelineOrder';
    import { NodeOwner } from '$lib/sim/effects/nodeOwner';
    import { N8AONode } from '$lib/sim/effects/ao/n8ao/N8AONode';
    import { AO_MASK_TOLERANCE, applyN8AOSettings } from '$lib/sim/effects/aoParams';
    import { OVERLAY_LAYER, VESSEL_LAYER } from '$lib/sim/layers';
    import { prepassDepth } from '$lib/sim/effects/waterHooks';
    import { isFarDepth } from '$lib/sim/depthBuffer';
    import { fxaa } from 'three/examples/jsm/tsl/display/FXAANode.js';
    import { smaa } from 'three/examples/jsm/tsl/display/SMAANode.js';
    import { environment } from '$lib/sim/stores/environment';
    import { qualitySettings } from '$lib/sim/stores/renderQuality';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';
    import { atmosphereExposure } from '$lib/sim/atmosphere/exposure';
    import { effectiveSun } from '$lib/sim/stores/effectiveSun';
    import { takramCloudsActive } from '$lib/sim/atmosphere/cloudsState';
    import { adaptationTarget, meanOfChannel, smoothAdaptation } from '$lib/sim/exposure/autoExposure';
    import { fluidComposite } from '$lib/sim/effects/fluid/surface';
    import { createTraaVelocity } from '$lib/sim/effects/traaVelocity';
    import { underwaterComposite } from '$lib/sim/underwater/nodes';
    import { bloom } from 'three/examples/jsm/tsl/display/BloomNode.js';
    import { BLOOM_RADIUS, BLOOM_STRENGTH, bloomClamp, bloomThreshold } from '$lib/sim/effects/bloomParams';
    import { renderFeatures, type RenderFeatures } from '$lib/sim/stores/renderFeatures';

    let { atmosphere }: { atmosphere: AtmosphereRuntime } = $props();
    const clouds = $derived($takramCloudsActive);
    const { renderer, scene, camera, autoRender, renderStage } = useThrelte();
    const gpu = renderer as unknown as WebGPURenderer;
    const pipeline = new RenderPipeline(gpu);
    pipeline.outputColorTransform = false;

    let builtFor: { camera: Camera; aa: 'fxaa' | 'smaa'; clouds: boolean; toneMapping: ToneMapping; fluid: unknown; features: string } | null = null;
    // The bloom node of the current pipeline (its threshold follows the exposure each frame).
    let bloomNode: { threshold: { value: number }; dispose(): void } | null = null;
    const bloomClampU = uniform(bloomClamp(1));
    // The scene camera's projection for the post passes (a quad renders with its own camera).
    const projInvU = uniform(new Matrix4());
    // The scene camera for the underwater passes (in a post pass three's camera nodes are the pass's own).
    const sceneCam = { projInv: projInvU, world: uniform(new Matrix4()), position: uniform(new Vector3()) };
    // The AO mask's pass: the vessel's layer alone, depth only (both faces: a face the boat's own
    // material culls is not the visible surface, and the depth test settles it).
    const VESSEL_ONLY = new Layers();
    VESSEL_ONLY.set(VESSEL_LAYER);
    const OVERLAY_ONLY = new Layers();
    OVERLAY_ONLY.set(OVERLAY_LAYER);
    /** The overlay's depth test tolerance (m): a cone touching the hull is not cut by the prepass's own jitter. */
    const OVERLAY_DEPTH_EPS = 0.02;
    const vesselDepthMaterial = new MeshBasicNodeMaterial({ side: DoubleSide, colorWrite: false });
    // A kept subscription: get() on a derived store recomputes it (a new object each frame → a rebuild).
    let features: RenderFeatures = get(renderFeatures);
    const offFeatures = renderFeatures.subscribe((f) => (features = f));
    // Nodes of the current pipeline, disposed when it is rebuilt (pass and AA render targets).
    let owned = new NodeOwner();
    // The velocity's unjittered projection, shared by every TRAA build (effects/traaVelocity.ts).
    const traaVelocity = createTraaVelocity();
    let traaOn = false;

    /** The pass rendered with the renderer's clear alpha at 0 (restored after). */
    function clearAlphaZero(p: { updateBefore(frame: unknown): unknown }, r: { getClearAlpha(): number; setClearAlpha(a: number): void }): void {
        const update = p.updateBefore.bind(p);
        p.updateBefore = (frame: unknown) => {
            const a = r.getClearAlpha();
            r.setClearAlpha(0);
            try { return update(frame); } finally { r.setClearAlpha(a); }
        };
    }

    function rebuild(cam: Camera, aa: 'fxaa' | 'smaa', withClouds: boolean, features: RenderFeatures) {
        // Everything this build creates, disposed on the next rebuild (render targets included).
        const own = new NodeOwner();
        const stages = pipelineOrder(features, { clouds: withClouds, fluid: !!fluidComposite.surface, aa });
        const scenePass = pass(scene, cam, { samples: 0 });
        // TRAA reprojects with the scene's velocity (a second render target, only when it runs).
        if (stages.includes('traa')) scenePass.setMRT(mrt({ output, velocity }));
        const depth = scenePass.getTextureNode('depth');
        // N8AO on the vessel (effects/aoParams.ts): half resolution, depth-aware upsampling, applied where
        // the visible surface is the boat — its own depth pass equals the scene's there — before the
        // aerial perspective. The vessel pass renders inside TRAA's jitter like the scene pass.
        let base: unknown = scenePass.getTextureNode('output');
        let aoNode: { dispose(): void } | null = null;
        let vesselPass: { dispose(): void } | null = null;
        if (stages.includes('ao')) {
            const vp = pass(scene, cam, { samples: 0 });
            vp.setLayers(VESSEL_ONLY);
            vp.overrideMaterial = vesselDepthMaterial;
            vesselPass = vp;
            // TSL's operator chains, loosely typed (as elsewhere in this file).
            type N = { r: N; z: N; lessThan(n: unknown): N; lessThanEqual(n: unknown): N; and(n: unknown): N; not(): N; sub(n: unknown): N; mul(n: unknown): N };
            const vesselDepth = vp.getTextureNode('depth') as never as N;
            const viewZ = (d: unknown): N => (getViewPosition(uv(), d as never, projInvU) as never as N).z;
            const sceneZ = viewZ(depth), vesselZ = viewZ(vesselDepth);
            const tolerance = (abs(vesselZ as never) as never as N).mul(AO_MASK_TOLERANCE);
            const onBoat = (isFarDepth(vesselDepth.r) as N).not().and((abs(sceneZ.sub(vesselZ) as never) as never as N).lessThanEqual(tolerance));
            const mask = select(onBoat as never, float(1), float(0));
            const n8 = new N8AONode({
                beautyNode: base, beautyTexture: scenePass.getTexture('output'),
                depthNode: depth, depthTexture: scenePass.getTexture('depth'),
                normalNode: null, normalTexture: null, scenePassNode: null, autoDetectTransparency: false,
                scene, camera: cam as never,
            });
            applyN8AOSettings(n8.configuration);
            aoNode = n8;
            const aoFactor = (n8.getTextureNode() as never as { r: never }).r;
            // The colour darkened, its alpha kept: the whole vec4 times the factor let the page behind the
            // canvas show through the boat's creases (white, with TRAA off).
            const b = base as never as { rgb: { mul(n: unknown): unknown }; a: unknown };
            base = own.own(convertToTexture(vec4(b.rgb.mul(mix(float(1), aoFactor, mask)) as never, b.a as never)));
        }
        // takram's aerial perspective (it also paints the sky where depth = 1), then the takram clouds
        // over the sky.
        let ap: { dispose(): void } | null = null;
        let composite: unknown = null;
        try {
            ap = atmosphere.aerialPerspective(base, depth, withClouds ? atmosphere.cloudsShadowLength() : undefined) as { dispose(): void };
            composite = withClouds ? atmosphere.cloudsComposite(ap, scenePass.getTexture('depth')) : null;
        } catch (e) {
            if (!withClouds) throw e;
            // Building the clouds' part failed: drop them (the sky handles the rest).
            console.error('[atmosphere] takram clouds composite failed', e);
            atmosphere.dropClouds();
            ap?.dispose();
            ap = atmosphere.aerialPerspective(base, depth) as { dispose(): void };
            composite = null;
        }
        let color: unknown = composite ?? ap;
        // takram's aerial perspective works in float32 Earth-centred coordinates (≈ 0.5 m apart at the Earth's
        // radius): for a point a few decimetres from the camera — the vessel under the on-board camera — its
        // view ray came out zero and the pixel NaN (black, a white bloom halo, flickering with the boat's
        // motion). Those pixels take the scene colour (the aerial perspective is nil that close); the test is
        // on the bits, as a WGSL compiler may fold x != x away.
        {
            type V = { rgb: V; x: V; y: V; z: V; bitAnd(n: unknown): V; equal(n: unknown): V; or(n: unknown): V };
            const c = (color as never as V).rgb;
            const nonFinite = (v: V) => (floatBitsToUint(v as never) as never as V).bitAnd(uint(0x7f800000)).equal(uint(0x7f800000));
            const bad = nonFinite(c.x).or(nonFinite(c.y)).or(nonFinite(c.z));
            color = vec4(select(bad as never, (base as never as V).rgb as never, c as never) as never, float(1));
        }
        // Under water (underwater/nodes.ts): the fog for underwater pixels — skipped at
        // runtime while the camera is clearly above the water.
        if (stages.includes('underwater')) {
            // A node, not a render-to-texture: above water it costs one skipped branch in the next pass.
            color = underwaterComposite({
                base, aerial: color, depth, camera: sceneCam,
                illuminanceAt: atmosphere.illuminanceAt as never,
            });
        }
        // The see-through overlays (the radar cones, OVERLAY_LAYER) in their own pass, composited here — after
        // takram's haze (in the scene they took the haze of what lay kilometres behind them) and the underwater
        // fog, over the sky too (it replaced them where the depth was empty) — depth-tested against the scene
        // without the water (the refraction prepass): the hull hides them, the water surface does not.
        {
            const op = pass(scene, cam, { samples: 0 });
            op.setLayers(OVERLAY_ONLY);
            clearAlphaZero(op, gpu);
            own.own(op);
            type V = { rgb: V; a: V; x: V; z: V; mul(n: unknown): V; add(n: unknown): V; oneMinus(): V; greaterThan(n: unknown): V; and(n: unknown): V; or(n: unknown): V; not(): V; sample(uv: unknown): V };
            const oc = (op.getTextureNode('output') as never as V).sample(screenUV);
            const od = (op.getTextureNode('depth') as never as V).sample(screenUV).x;
            const occ = select(prepassDepth.on.greaterThan(0.5), (prepassDepth.tex as V).sample(screenUV).x as never, (depth as never as V).sample(screenUV).x as never) as never as V;
            const viewZ = (d: V): V => (getViewPosition(screenUV, d as never, projInvU) as never as V).z;
            // In front of the occluder (view z grows towards the camera), or nothing behind.
            const shown = (isFarDepth(od) as never as V).not().and((isFarDepth(occ) as never as V).or(viewZ(od).greaterThan((viewZ(occ) as never as { sub(n: unknown): V }).sub(OVERLAY_DEPTH_EPS))));
            const c = color as never as V;
            color = vec4(select(shown as never, c.rgb.mul(oc.a.oneMinus()).add(oc.rgb) as never, c.rgb as never) as never, float(1));
        }
        // TRAA: resolves the jittered scene (with the haze and the clouds) before the spray, which
        // renders unjittered on its own (no ghosting); it owns the pipeline's camera jitter.
        let traaNode: { dispose(): void } | null = null;
        traaOn = stages.includes('traa');
        if (traaOn) {
            traaNode = own.ownWithInput(traa(color as never, depth as never, scenePass.getTextureNode('velocity') as never, cam) as never as { dispose(): void; getTextureNode(): unknown });
            traaVelocity.adopt(traaNode);
            // Its output texture: the spray's convertToTexture below then takes it as is (no extra copy).
            color = (traaNode as never as { getTextureNode(): unknown }).getTextureNode();
        }
        // The fluid spray, drawn as liquid over the scene (before tone mapping; it refracts the scene).
        const fluid = fluidComposite.surface;
        if (fluid) {
            // One render of the graded scene, read both as the base colour and as what the liquid refracts.
            const graded = own.own(convertToTexture(color as never));
            color = fluid.composite(graded, graded, scenePass.getTextureNode('depth'));
        }
        // The HDR image the auto exposure measures (before the bloom adds to it).
        const hdr = color;
        bloomNode = null;
        if (stages.includes('bloom')) {
            // The input clamped (bloomClamp): the sun's disc would otherwise flood the frame.
            const clamped = min(color as never, bloomClampU);
            const b = bloom(clamped as never, BLOOM_STRENGTH, BLOOM_RADIUS, bloomThreshold(gpu.toneMappingExposure)) as never as { threshold: { value: number }; dispose(): void };
            bloomNode = b;
            color = (color as never as { add(n: unknown): unknown }).add(b);
        }
        const toned = renderOutput(color as never);
        const aaNode = stages.includes('traa') ? null : own.ownWithInput(aa === 'fxaa' ? fxaa(toned) : smaa(toned));
        // Opaque on the canvas: no pass's alpha lets the page behind it show through.
        pipeline.outputNode = vec4(((aaNode ?? toned) as never as { rgb: never }).rgb, float(1)) as never;
        pipeline.needsUpdate = true;
        for (const n of [scenePass, ap, bloomNode, aoNode, vesselPass]) own.own(n);
        // takram's SkyNode has no dispose for its stars' render target: owned here, or each rebuild strands one.
        own.own((ap as never as { skyNode?: { starsNode?: unknown } } | null)?.skyNode?.starsNode);
        owned.disposeAll();
        owned = own;
        builtFor = { camera: cam, aa, clouds: withClouds, toneMapping: gpu.toneMapping, fluid: fluidComposite.surface, features: pipelineKey(features) };
        // The auto exposure measures the same HDR colour, before exposure and tone mapping.
        lumMaterial.fragmentNode = vec4(log(max(luminance((hdr as never as { rgb: never }).rgb), float(1e-8))), 0, 0, 1);
        lumMaterial.needsUpdate = true;
    }

    // Auto exposure: a 64×64 log-luminance copy of the HDR image, read back asynchronously every few
    // frames (no stall); its mean against the clear-sky mean gives the adaptation factor.
    const LUM_SIZE = 64;
    const LUM_EVERY = 6;
    const lumTarget = new RenderTarget(LUM_SIZE, LUM_SIZE, { type: FloatType, depthBuffer: false });
    const lumMaterial = new NodeMaterial();
    lumMaterial.name = 'AutoExposureLuminance';
    const lumQuad = new QuadMesh(lumMaterial);
    let lumState: unknown = undefined;
    let lumPending = false;
    let lumFrame = 0;
    let meanLog = Number.NaN;
    let adaptation = 1;
    // ?aedbg logs the measured mean log-luminance (to recalibrate CLEAR_LOG_LUMINANCE_KNOTS).
    const debugAE = typeof location !== 'undefined' && location.search.includes('aedbg');

    function measureLuminance() {
        if (lumPending || ++lumFrame % LUM_EVERY !== 0) return;
        lumState = RendererUtils.resetRendererState(gpu, lumState as never);
        gpu.setRenderTarget(lumTarget);
        lumQuad.render(gpu);
        RendererUtils.restoreRendererState(gpu, lumState as never);
        lumPending = true;
        gpu.readRenderTargetPixelsAsync(lumTarget, 0, 0, LUM_SIZE, LUM_SIZE).then(
            (data) => {
                meanLog = meanOfChannel(data as Float32Array, 4);
                lumPending = false;
                if (debugAE) console.log('[ae]', JSON.stringify({ el: +get(effectiveSun).elevationDeg.toFixed(2), meanLog: +meanLog.toFixed(3), adaptation: +adaptation.toFixed(3) }));
            },
            () => (lumPending = false),
        );
    }

    // The physical sky's radiance spans ~100× with sun elevation: the slider is relative to the
    // measured per-elevation exposure; auto exposure adapts within ±2 EV around it.
    function updateExposure(dt: number) {
        const env = get(environment);
        const el = get(effectiveSun).elevationDeg;
        adaptation = smoothAdaptation(adaptation, env.autoExposure ? adaptationTarget(meanLog, el) : 1, dt);
        gpu.toneMappingExposure = env.exposure * atmosphereExposure(el) * adaptation;
    }

    autoRender.set(false);
    useTask((delta) => {
        const cam = camera.current;
        if (!cam) return;
        const aa = get(qualitySettings).antialias;
        if (builtFor?.camera !== cam || builtFor.aa !== aa || builtFor.clouds !== clouds || builtFor.toneMapping !== gpu.toneMapping || builtFor.fluid !== fluidComposite.surface || builtFor.features !== pipelineKey(features)) {
            rebuild(cam, aa, clouds, features);
        }
        updateExposure(Math.min(delta, 0.1));
        // The rig moves the camera without updating its matrix (three does it inside the scene pass,
        // after this): refreshed here for the passes that read it before (N8AO's reconstruction).
        cam.updateMatrixWorld();
        projInvU.value.copy(cam.projectionMatrixInverse);
        sceneCam.world.value.copy(cam.matrixWorld);
        sceneCam.position.value.setFromMatrixPosition(cam.matrixWorld);
        if (traaOn) traaVelocity.beforeRender(cam);
        if (bloomNode) {
            bloomNode.threshold.value = bloomThreshold(gpu.toneMappingExposure);
            bloomClampU.value = bloomClamp(gpu.toneMappingExposure);
        }
        pipeline.render();
        measureLuminance();
    }, { stage: renderStage, autoInvalidate: false });

    onDestroy(() => {
        offFeatures();
        autoRender.set(true);
        owned.disposeAll();
        pipeline.dispose();
        lumTarget.dispose();
        lumMaterial.dispose();
        vesselDepthMaterial.dispose();
    });
</script>
