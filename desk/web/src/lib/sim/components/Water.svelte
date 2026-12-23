<!--
  Water — Airy-spectrum-displaced surface, with the scene behind seen through
  per-channel Beer–Lambert absorption, the trail's foam, and ripple-perturbed
  normals fed into a PBR node material (three's MeshStandardNodeMaterial, TSL).
  The tile grid and the ripple normals port Infinite Ocean's water.gdshader.

  Structure:

    Vertex (positionNode):
      • Airy-spectrum height of the sea of the plant (/fcs/plant/sea; $lib/waves
        sea.ts is the TS reference): the steady component set in a float
        data texture, sim-time phase →
        object-space y offset. Distance-from-vessel fade matches Godot's
        vertex_distance_clamped × (full to 45 m, 0 at 85 m).
      • Macro normal: the analytic gradient from the same one-pass sum.

    Fragment (normalNode + colorNode):
      • Three noise textures (texture_normal / texture_normal2 /
        wave_bump) sampled at xz/10 + xz/noise_scale, scrolled by two
        time vectors, blended exactly as Godot does. Plus a 4th higher-
        frequency layer (xz/2) for the fine surface ripple Godot's
        reference has but we were missing.
      • Tangent-space ripple combined with the macro normal in world
        space, transformed to view space for the standard BRDF + IBL
        pipeline.
      • Colour: the refraction prepass (the SCREEN_TEXTURE / DEPTH_TEXTURE
        equivalents WebGPU doesn't expose natively) gives the scene behind
        and the water thickness to it; the scene is emitted through the
        water type's absorption, the body colour lit, the trail's foam and
        bubbles over both.

  Refraction prepass: every frame, after the main stage updates the vessel
  pose and BEFORE the render stage draws to canvas, we hide the water and
  render scene-without-water to a RenderTarget with a DepthTexture. The
  fragment shader samples both for the underwater look-through and the
  water thickness behind the surface.
-->
<script lang="ts">
    import { T, useStage, useTask, useThrelte } from '@threlte/core';
    import { onDestroy, untrack } from 'svelte';
    import { get } from 'svelte/store';
    import {
        DepthFormat, DepthTexture,
        Group, HalfFloatType, LinearFilter, LinearMipmapLinearFilter,
        PerspectiveCamera, PlaneGeometry, RenderTarget,
        UnsignedShortType, Vector2, type Mesh,
    } from 'three';
    import { MeshStandardNodeMaterial } from 'three/webgpu';
    import {
        Fn, If, Loop, attribute, int, varying,
        cameraFar, cameraNear, cameraPosition, cameraViewMatrix,
        clamp, dFdx, dFdy, distance, dot, exp,
        float, fwidth, length, max, min, mix, modelWorldMatrix,
        normalize, perspectiveDepthToViewZ,
        positionLocal, positionPrevious, positionView, positionWorld, reflect,
        screenUV, select, smoothstep, sqrt, step, texture, textureLevel,
        time, uniform, vec2, vec3, vec4,
    } from 'three/tsl';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import { renderHiding, renderWithoutSky } from '$lib/sim/effects/skylessRender';
    import { activeTerrain } from '$lib/sim/terrain/active';
    import { renderFeatures } from '$lib/sim/stores/renderFeatures';
    import { SAA_K, SAA_MAX } from '$lib/sim/effects/specularAA';
    import { qualitySettings, refractionSize, renderQuality } from '$lib/sim/stores/renderQuality';
    import { cloudReceivedShadow } from '$lib/sim/clouds/field';
    import { waterReflection } from '$lib/sim/effects/reflectionState';
    import { forwardDepth } from '$lib/sim/depthBuffer';
    import { mirrorEnvironment } from '$lib/sim/effects/waterReflection';
    import { makeGodotNoiseNormal } from '$lib/sim/noiseTexture';
    import { sea } from '$lib/waves/store';
    import { macroNormal, waveSurface, waveUniforms, writeSea } from '$lib/waves/surface';
    import { bandSample, detail, optics, prepassDepth, runup, trail, trailSample, trailSampleFine, wakeBands } from '$lib/sim/effects/waterHooks';
    import { FURROW_DEPTH, TILT_T } from '$lib/sim/effects/trail/params';
    import { FINE_RIPPLE_NOISE, furrowRippleNode, normalMapSlopeRms } from '$lib/sim/effects/trail/furrowShading';
    import { fineTrailOffset } from '$lib/sim/effects/trail/sources';
    import { COARSE_RENDER_ORDER, FINE_RENDER_ORDER, FINE_SIZE, FINE_SPACING, fineTileCentre, fineTileGeometry } from '$lib/sim/effects/wake/fineTile';
    import { GROUP_SCALE_XZ, SUBDIVIDED_TILES, TILE_SIZE, flatTilesGeometry, tileGeometry } from '$lib/sim/effects/waterTiles';
    import { createUndersideMaterial, undersideVisible } from '$lib/sim/underwater/underside';
    import { createPrepassLatch } from '$lib/sim/underwater/state';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';
    import { rainRippleSlope } from '$lib/sim/effects/rainRipples';
    import { detailSlope } from '$lib/sim/effects/detailNormals';
    import { BUBBLE_TINT, FOAM_ALBEDO_FRESH, FOAM_ALBEDO_RESIDUAL, FOAM_TINT } from '$lib/sim/effects/foamOptics';

    let { target, atmosphere }: { target?: Group | undefined; atmosphere: AtmosphereRuntime } = $props();

    const ctx = useThrelte();

    // The coarse tile grid (effects/waterTiles.ts): a mesh per subdivided tile (geometry shared per
    // subdivision), the flat ones merged into one.
    const geomBySub = new Map<number, PlaneGeometry>();
    function geometryFor(sub: number): PlaneGeometry {
        let g = geomBySub.get(sub);
        if (!g) geomBySub.set(sub, (g = tileGeometry(sub)));
        return g;
    }
    const flatGeometry = flatTilesGeometry();

    // Godot's three NoiseTexture2D sub-resources (parameters copied
    // verbatim from viewer/scenes/water_plane.tscn):
    //   texture_normal  ← Perlin freq=0.032, bump=1.6
    //   texture_normal2 ← OpenSimplex2 FBm seed=22, freq=0.003,
    //                     lac=1.6, gain=0.47, wstr=0.53, bump=21.8
    //   wave_bump       ← ValueCubic FBm, gain=0.34, wstr=0.6, bump=8.0
    const textureNormal  = makeGodotNoiseNormal({
        size: 256,
        noiseType: 'Perlin',
        frequency: 0.032,
        bumpStrength: 1.6,
    });
    const textureNormal2 = makeGodotNoiseNormal({
        size: 256,
        noiseType: 'OpenSimplex2',
        seed: 22,
        frequency: 0.003,
        lacunarity: 1.6,
        gain: 0.47,
        weightedStrength: 0.53,
        bumpStrength: 21.8,
        seamlessBlendSkirt: 0.532,
    });
    const waveBump       = makeGodotNoiseNormal({
        size: 256,
        noiseType: 'ValueCubic',
        gain: 0.34,
        weightedStrength: 0.6,
    });
    // Extra fine-detail ripple layer — NOT in Godot's reference, but it
    // closes the visual gap on close-up wave texture (sub-meter scale).
    // Higher freq than texture_normal so the perturbation contributes
    // independent detail rather than reinforcing the macro ripple.
    const fineRipple = makeGodotNoiseNormal({
        ...FINE_RIPPLE_NOISE,         // the furrow's ripple scales read the same period
        noiseType: 'Perlin',
        bumpStrength: 0.9,
    });

    // --- Refraction render target ------------------------------------
    // Color + dedicated depth texture; mipmaps on color so the
    // underwater refraction sample can be slightly blurred at oblique
    // angles (matches Godot's `filter_linear_mipmap` SCREEN_TEXTURE).
    function makeTarget(w: number, h: number): RenderTarget {
        const depth = new DepthTexture(w, h);
        depth.format = DepthFormat;
        depth.type = UnsignedShortType;
        const t = new RenderTarget(w, h, { depthTexture: depth, type: HalfFloatType });
        t.texture.generateMipmaps = true;
        t.texture.minFilter = LinearMipmapLinearFilter;
        t.texture.magFilter = LinearFilter;
        return t;
    }
    let quality = get(qualitySettings);
    const initSize = get(ctx.size);
    const initialRefractionSize = refractionSize(initSize.width, initSize.height, quality);
    const refractTarget = makeTarget(initialRefractionSize.width, initialRefractionSize.height);
    // The overlays' occluder (the scene without the water): RenderPipeline's overlay composite.
    prepassDepth.tex.value = refractTarget.depthTexture;
    prepassDepth.on.value = 1;

    // Whether the surface is seen from below (the underwater path runs): its meshes shown; the prepass full
    // size while it runs and a few seconds after (each resize reallocates the target).
    let undersideOn = $state(false);
    let prepassBig = false;
    const prepassLatch = createPrepassLatch();
    const resizeRefraction = () => {
        const s = get(ctx.size);
        const { width, height } = refractionSize(s.width, s.height, { ...quality, underwater: prepassBig });
        refractTarget.setSize(width, height);
    };
    const offSize = ctx.size.subscribe(resizeRefraction);
    const offQuality = qualitySettings.subscribe((q) => {
        quality = q;
        resizeRefraction();
    });

    // --- TSL uniforms ------------------------------------------------
    const u_ripple_time      = uniform(0.0);
    const u_saa              = uniform(1.0);   // 1: specular AA on (the Graphics panel's switch)
    $effect(() => { u_saa.value = $renderFeatures.specularAA ? 1 : 0; });

    // The sea of the plant: $lib/waves/surface (the wave function shared with the effects layers),
    // written in the task below.
    const u_noise_scale      = uniform(20.0);
    const u_wave_direction   = uniform(new Vector2( 0.5, -0.2));
    const u_wave_direction2  = uniform(new Vector2(-0.5,  0.5));
    const u_time_scale       = uniform(0.2);
    const u_bump_strength    = uniform(1.0);
    // The water thickness behind the surface is offset by this much (m) before its absorption.
    const u_depth_offset     = uniform(0.1);

    // Texture nodes
    const t_normal      = texture(textureNormal);
    const t_normal2     = texture(textureNormal2);
    const t_wave_bump   = texture(waveBump);
    const t_fine        = texture(fineRipple);
    const t_depth       = texture(refractTarget.depthTexture!);

    // --- TSL functions ----------------------------------------------

    // Combined ripple normal in world space. Three Godot-matched layers
    // (texture_normal / texture_normal2 / wave_bump) blended exactly as
    // water.gdshader does, plus a fine-detail Perlin layer at xz/2 to
    // close the close-up texture gap.
    const rippleNormal = Fn(([xz, t]: [any, any]) => {
        const t1 = u_wave_direction.mul(t).mul(u_time_scale);
        const t2 = u_wave_direction2.mul(t).mul(u_time_scale);

        const na = t_normal.sample(xz.div(10).add(t1.div(10))).rgb;
        const nb = t_normal2.sample(xz.div(10).add(t2.div(10))).rgb;
        const normalBlend = mix(na, nb, float(0.5));

        const wba = t_wave_bump.sample(xz.div(u_noise_scale).add(t1)).rgb;
        const wbb = t_wave_bump.sample(xz.div(u_noise_scale).add(t2)).rgb;
        const waveBumpBlend = mix(wba, wbb, float(0.3));

        const godotMixed = mix(waveBumpBlend, normalBlend, float(0.5));

        // Fine-detail layer — sample at sub-meter scale with a slower
        // scroll so the eye doesn't lock onto the macro ripple's drift.
        const tf = u_wave_direction.mul(t).mul(u_time_scale).mul(0.4);
        const fine = t_fine.sample(xz.div(2).add(tf)).rgb;
        const combined = mix(godotMixed, fine, float(0.25));

        const tangent = combined.mul(2).sub(1);
        return normalize(
            vec3(
                tangent.x.mul(u_bump_strength),
                float(1.0),
                tangent.y.mul(u_bump_strength),
            ),
        );
    });

    // The ripples for the surface seen from below: two of the five layers (the Perlin normal and the wave
    // bump, as blended above) — the shading of a surface covering most of the screen from below.
    const rippleBelow = Fn(([xz, t]: [any, any]) => {
        const t1 = u_wave_direction.mul(t).mul(u_time_scale);
        const na = t_normal.sample(xz.div(10).add(t1.div(10))).rgb;
        const wb = t_wave_bump.sample(xz.div(u_noise_scale).add(t1)).rgb;
        const tangent = mix(wb, na, float(0.5)).mul(2).sub(1);
        return normalize(vec3(tangent.x.mul(u_bump_strength), float(1.0), tangent.y.mul(u_bump_strength)));
    });

    // --- Material + node graph ---------------------------------------
    // MeshStandardNodeMaterial gives us Three's full Cook-Torrance GGX
    // BRDF + IBL from scene.environment, with TSL node hooks.
    //
    // roughness=0.02 → near-mirror sky reflection at grazing angles.
    // metalness=0 — water is dielectric.
    const material = new MeshStandardNodeMaterial({
        metalness: 0.0,
        roughness: 0.02,
        color: 0xffffff,
    });
    // Cloud shadows: the sun's shadow term × cumulus transmittance above each fragment.
    material.receivedShadowNode = cloudReceivedShadow;
    // The terrain and the boat mirrored in the water (Atmosphere sky, the reflection feature): its
    // environment's radiance swaps to the mirror's where the reflector saw something.
    const offReflection = waterReflection.subscribe((r) => {
        material.envNode = r ? mirrorEnvironment(r) : null;
        material.needsUpdate = true;
    });

    // positionNode: the sea η (waveSurface .x), plus the spectral wake (wake/) unless the exact
    // surface is on: the broad band everywhere, the strut band on the fine tile only (its 0.3 m
    // coarse vertices would alias it). The fine tile samples through f64 offsets (wakeBands.*.fine):
    // precise at 4 cm ~100 km out; the coarse tiles through world − origin (f32, fine at 1 m).
    const fineAttr = attribute('wakeFine', 'float');
    // slot.fine = the fine tile's centre − the band origin, so local + fine is band-relative.
    const wakeRel = (slot: typeof wakeBands.broad, local: any, world: any): any =>
        select(fineAttr.greaterThan(0.5), local.add(slot.fine), world.sub(slot.origin));
    const worldXZv = modelWorldMatrix.mul(vec4(positionLocal, float(1))).xz;
    const relB = wakeRel(wakeBands.broad, positionLocal.xz, worldXZv);
    const relS = wakeRel(wakeBands.strut, positionLocal.xz, worldXZv);
    // Sampled per vertex (the fragment stage is at its 16-sampler limit): the slopes reach the
    // fragment as a varying — 8 cm vertices resolve the strut band on the fine tile, 0.3 m ones the
    // broad band's 1 m cells elsewhere.
    const wakeV = bandSample(wakeBands.broad, relB).add(bandSample(wakeBands.strut, relS).mul(fineAttr));
    const vWakeSlope: any = varying(wakeV.yz, 'vWakeSlope');
    const vFine = varying(fineAttr, 'vFine');
    material.positionNode = Fn(() => {
        const h = waveSurface(worldXZv).x;
        // The fine tile: the trail's furrow (−depth·T) and the run-up hump at each strut's leading edge.
        const trV: any = trailSampleFine(positionLocal.xz, worldXZv);
        const hump = float(0).toVar();
        Loop({ start: int(0), end: runup.count, condition: '<' }, ({ i }: any) => {
            const r: any = runup.items.element(i);
            const d2 = positionLocal.xz.sub(r.xy).dot(positionLocal.xz.sub(r.xy));
            hump.addAssign(r.z.mul(exp(d2.negate().div(r.w.mul(r.w).mul(2)))));
        });
        const local = hump.sub(trV.x.mul(FURROW_DEPTH)).mul(fineAttr);
        const displaced = positionLocal.add(vec3(float(0), h.add(wakeV.x.add(local).mul(wakeBands.height)), float(0))).toVar();
        // TRAA's velocity: VelocityNode's previous position is the geometry's own (the flat plane) unless
        // assigned — the displaced surface, so the velocity is the camera's and the tiles' motion (the
        // waves' few mm per frame ignored); the flat-plane offset smeared the water's history.
        positionPrevious.assign(displaced);
        return displaced;
    })();
    // Coarse tiles leave the fine tile's square to it (the discard still shades: drawn after the fine
    // tile, their fragments there fail the depth test first — fineTile.ts FINE_RENDER_ORDER).
    material.maskNode = Fn(() => {
        const box = wakeBands.fineBox;
        const d = positionWorld.xz.sub(box.xy).abs();
        const insideFine = box.z.greaterThan(0).and(d.x.lessThan(box.z)).and(d.y.lessThan(box.z));
        return vFine.greaterThan(0.5).or(insideFine.not());
    })();

    // The fragment's macro normal: ONE node instance referenced by both
    // normalNode and the fresnel path in colorNode, so the fragment stage
    // runs the wave sum once.
    const macroFragment = macroNormal(positionWorld.xz);
    // The trail (T, F, B, R) and Poseidon's detail (holes R, G; streaks B, A) at the fragment: one sample
    // each, shared by the normal, roughness and colour nodes. The detail through its mipmaps: its 3 mm
    // texels sparkle beyond a few metres at level 0.
    const trF: any = trailSample(positionWorld.xz);
    const dt4: any = detail.sample(positionWorld.xz.div(1.7));
    // The furrow's small-scale slope (effects/trail/furrowShading.ts): capillary ripples drawn where
    // they span ≥ 4 pixels, their variance left to the roughness where not; the turbulent swirls (the
    // detail's fbm, ∝ T). Shared by the normal, the roughness and the colour's Fresnel.
    const furrow = furrowRippleNode(t_fine, positionWorld.xz, u_ripple_time, trF.x, length(fwidth(positionWorld.xz)),
        normalMapSlopeRms(fineRipple.image.data as Uint8Array));
    const furrowTilt: any = vec3(furrow.slope.x.negate(), float(0), furrow.slope.y.negate());
    const turb: any = vec3(dt4.z.sub(0.409), float(0), dt4.w.sub(0.409)).mul(trF.x.mul(TILT_T / 0.133));
    // The ripples' normal (5 texture samples) and their distance fade: ONE node each, shared by the
    // water's normal and its Fresnel term (computed twice per pixel before).
    const rippleW: any = rippleNormal(positionWorld.xz, u_ripple_time);
    // Ripples fade out with distance: far away they only alias at grazing angles, and tilted
    // reflection rays there sampled the sky environment's lower hemisphere (takram's dark
    // virtual ground) as a band along the horizon. A flat far surface mirrors the sky.
    const rippleFadeW: any = float(1).sub(smoothstep(float(150), float(600), distance(positionWorld, cameraPosition)));
    // The water's world normal (macro + ripples + the wake's and the trail's tilts), ONE node shared by
    // the normal (below, with the horizon clamp) and the roughness (its screen derivatives: specular AA).
    const nWater: any = Fn(() => {
        const xz = positionWorld.xz;
        const ripple = rippleW;
        const rippleFade = rippleFadeW;
        const n0 = normalize(macroFragment.add(ripple.sub(vec3(float(0), float(1), float(0))).mul(rippleFade)));
        // The spectral wake's slopes (both bands; physical, no level factor).
        const wakeTilt = vec3(vWakeSlope.x.negate(), float(0), vWakeSlope.y.negate());
        // Short-crested detail in many directions (normals only) breaks up straight lines.
        const ds: any = detailSlope(xz, u_ripple_time).mul(rippleFade);
        // Rain ripples where the spray lands (normals only), skipped where none lands,
        // faded out beyond 40 m (sub-pixel there).
        const rain: any = vec2(0, 0).toVar();
        const landing: any = trF.w.mul(float(1).sub(smoothstep(float(20), float(40), distance(positionWorld, cameraPosition))));
        If(landing.greaterThan(0.002), () => {
            rain.assign(rainRippleSlope(xz, time, landing));
        });
        // The furrow — its turbulent swirls and its capillary ripples (shared above).
        const tilt = wakeTilt.add(turb).add(furrowTilt).add(vec3(ds.x.negate(), float(0), ds.y.negate())).add(vec3(rain.x.negate(), float(0), rain.y.negate()));
        return normalize(n0.add(tilt));
    })();

    // The furrow's unresolved slope variance widens the highlight (α² += 2σ²): three's image-based
    // lighting then lowers the grazing reflection — the dark stripe of the photos, kept at distance.
    // Specular AA (effects/specularAA.ts): where the normal changes within a pixel its variance widens
    // the highlight too — α² += min(SAA_K·(|∂n/∂x|² + |∂n/∂y|²), SAA_MAX).
    const roughBase = float(0.02);
    const ndx: any = dFdx(nWater), ndy: any = dFdy(nWater);
    const nd2 = dot(ndx, ndx).add(dot(ndy, ndy));
    const alpha2 = roughBase.pow(4).add(furrow.unresolved.mul(2)).add(min(nd2.mul(SAA_K), SAA_MAX).mul(u_saa));
    material.roughnessNode = min(float(1), sqrt(sqrt(alpha2)));

    // normalNode is consumed as a VIEW-space normal (NodeMaterial.setupNormal → normalView), so
    // the world-space macro + ripple normal is rotated into view space here. Handing the world
    // normal over directly made the water lighting follow the camera.
    material.normalNode = Fn(() => {
        const n = nWater;
        // Grazing-angle horizon clamp: where the reflected ray would dip below the horizon, bend
        // the normal to the half-vector of the view and the reflection clamped just above it (real
        // waves hide those back-facing facets). Otherwise near-horizon reflections flip between the
        // sky and the environment's lower hemisphere (takram's dark virtual ground) — dark stripes.
        const V = normalize(cameraPosition.sub(positionWorld));
        const R = reflect(V.negate(), n);
        const Rc = normalize(vec3(R.x, max(R.y, float(0.02)), R.z));
        // At every distance: fading it in (tried 50 → 150 m) brought the dark stripes back just below
        // the horizon, where facets 50–150 m away reflect the environment's lower hemisphere.
        const world = select(R.y.lessThan(0.02), normalize(V.add(Rc)), n);
        return cameraViewMatrix.transformDirection(world);
    })();

    // The water's colour under the takram sky: the scene behind, per-channel Beer–Lambert through the water
    // thickness, emitted; the water type's body lit; the trail's foam and bubbles over it.
    {
        // The refraction prepass's depth at this pixel → the water thickness `gap` (m) behind the surface
        // (both view z negative: the gap is waterViewZ − sceneViewZ, positive when the scene is behind).
        const sceneDepthSample = t_depth.sample(screenUV).x;
        const sceneViewZ = perspectiveDepthToViewZ(sceneDepthSample, cameraNear, cameraFar);
        const waterViewZ = positionView.z;
        const gap = waterViewZ.sub(sceneViewZ).add(u_depth_offset);
        // Refract only real geometry behind the water: where the prepass saw nothing (depth ≈ far) the sky
        // is not drawn there (skylessRender.ts) — the body colour instead.
        const refrValid = step(float(0.0), gap).mul(step(forwardDepth(sceneDepthSample), float(0.9999)));
        // Per-channel Beer–Lambert through the water thickness `gap` (m) — the scene
        // behind · e^(−σd) emitted where real geometry is behind the water, the water type's body
        // albedo · (1 − e^(−σd)) lit; deep water (nothing behind) is the body colour.
        const T = exp(optics.sigma.mul(gap.max(0)).negate()).mul(refrValid);
        const sceneBehind = textureLevel(refractTarget.texture, screenUV, gap.mul(0.12).clamp(0, 2.5)).rgb;
        // The trail's foam through Poseidon's detail texture: cellular holes (R, G) and streaks (B).
        const holes = dt4.x.mul(0.6).add(dt4.y.mul(0.4));
        const foamIn = trF.y.mul(float(0.7).add(dt4.z.sub(0.409).mul(0.6)));
        const coverage = smoothstep(holes.sub(0.05), holes.add(0.05), foamIn.mul(0.8));
        const foamAll = coverage;
        // Measured foam optics (effects/foamOptics.ts): albedo 0.5 fresh → 0.05 residual with the foam
        // level (its decay is its age), slightly cyan-white; the bubbles shift the body towards turquoise
        // and whiten the core of the strut's bubble line.
        const foamLevel = trF.y.clamp(0, 1);
        const foamColor = vec3(...FOAM_TINT).mul(foamLevel.mul(FOAM_ALBEDO_FRESH - FOAM_ALBEDO_RESIDUAL).add(FOAM_ALBEDO_RESIDUAL));
        const bubbles = trF.z.mul(0.6).mul(foamAll.oneMinus());
        const core = smoothstep(float(0.6), float(1), trF.z).mul(0.5);
        const bodyColor = mix(vec3(optics.body as never), vec3(...BUBBLE_TINT).mul(0.08), bubbles);
        const atmoAlbedo = mix(mix(bodyColor.mul(vec3(1).sub(T)), vec3(...FOAM_TINT).mul(FOAM_ALBEDO_FRESH), core), foamColor, foamAll);
        const atmoEmissive = sceneBehind.mul(T).mul(foamAll.oneMinus());
        material.colorNode = atmoAlbedo;
        material.emissiveNode = atmoEmissive;
    }

    // The water seen from below (underwater/underside.ts): its own back-face meshes on the same displaced
    // geometry and coarse-tile mask, shown only while the underwater path runs.
    const underside = createUndersideMaterial({
        // The wave geometry's normal, per vertex and interpolated (the waves' and the wake's slopes, no ripple
        // layers): the per-pixel wave sum and ripple reads of the top side's normal, over most of the
        // screen from below, cost ≈ 1 ms. Smooth enough for the warp and the grazing mirror.
        positionNode: material.positionNode,
        normalWorld: normalize(varying(macroNormal(positionWorld.xz), 'vUndersideMacro').add(vec3(vWakeSlope.x.negate(), float(0), vWakeSlope.y.negate()))),
        rippleNormal: rippleBelow(positionWorld.xz, u_ripple_time),
        foam: trF.y,
        refraction: refractTarget.texture, refractionDepth: refractTarget.depthTexture!,
        illuminanceAt: untrack(() => atmosphere).illuminanceAt as never,
    });
    underside.maskNode = material.maskNode;
    let fineUnderside = $state<Mesh | undefined>(undefined);

    let group = $state<Group | undefined>(undefined);
    let rippleClock = 0;
    const fineGeometry = fineTileGeometry(FINE_SIZE, FINE_SPACING);
    let fineMesh = $state<Mesh | undefined>(undefined);
    const fineOn = $derived($renderQuality !== 'low');                 // Medium / High: the strut band exists

    // wave_t is the SHARED local sim clock owned by poseTracker.
    // Vessel.svelte ticks it once per frame (vessel-update stage,
    // before mainStage); we just read the current value here so boat
    // pose and wave phase stay locked to the same simulated time.
    // The ripple clock (purely cosmetic noise scroll) stays local.
    const MAX_FRAME_DT_S = 0.032;

    useTask((delta) => {
        const dt = Math.min(delta, MAX_FRAME_DT_S);
        const simT = poseTracker.currentSimT();
        waveUniforms.t.value = simT;
        writeSea(get(sea), simT);
        rippleClock += dt;
        (u_ripple_time as unknown as { value: number }).value = rippleClock;
        const below = undersideVisible();
        if (below !== undersideOn) undersideOn = below;
        const big = prepassLatch(below, dt);
        if (big !== prepassBig) {
            prepassBig = big;
            resizeRefraction();                               // full size under water (state.ts createPrepassLatch)
        }
        if (group && target) {
            group.position.x = target.position.x;
            group.position.z = target.position.z;
            waveUniforms.center.value.set(group.position.x, group.position.z);
        }
        if (fineMesh && target && fineOn) {
            const [fx, fz] = fineTileCentre(target.position, (wakeBands.strut.on.value as number) > 0.5 ? wakeBands.forwardF64 : null, FINE_SPACING);
            fineMesh.position.set(fx, 0, fz);
            fineUnderside?.position.set(fx, 0, fz);
            wakeBands.fineBox.value.set(fx, fz, FINE_SIZE / 2);
            const [fu, fv] = fineTrailOffset(fx, fz, { n: trail.n.value as number, dx: trail.dx.value as number, furrow: true });
            trail.fineOffset.value.set(fu, fv);
        } else {
            wakeBands.fineBox.value.z = -1;
        }
    });

    // Refraction prepass on/off. Required for the underwater
    // look-through and foam edge sampling in the water material's
    // colorNode. Disable to halve per-frame GPU cost if needed.
    const REFRACTION_PREPASS = true;

    // Refraction pre-pass — AFTER mainStage (vessel pose is already at
    // this frame's position) and BEFORE renderStage (canvas render
    // samples a fresh refraction target). The pre-pass renders the
    // scene without water into refractTarget; its color + depth are
    // bound to the water material's colorNode for underwater look-
    // through and foam edges.
    const refractionStage = useStage('water-refraction', {
        after: ctx.mainStage,
        before: ctx.renderStage,
    });

    useTask(() => {
        if (!REFRACTION_PREPASS) return;
        if (!group) return;
        // Threlte 8 types `ctx.renderer` as WebGLRenderer | WebGPURenderer,
        // but the Canvas createRenderer prop pinned this branch to
        // WebGPURenderer (with WebGL2 backend fallback). Cast to the
        // common renderer surface — `render()` (sync, queues internally
        // if init() hasn't resolved) replaces the deprecated renderAsync().
        const renderer = ctx.renderer as unknown as {
            getRenderTarget: () => RenderTarget | null;
            setRenderTarget: (t: RenderTarget | null) => void;
            clear: () => void;
            render: (scene: unknown, camera: unknown) => void;
        };
        const scene = ctx.scene;
        const cam = get(ctx.camera) as PerspectiveCamera;
        if (!renderer || !scene || !cam) return;

        // Hidden from the pass it samples: the water (all its tiles and the fine one) — and the terrain,
        // which only adds shading there (renderHiding). The prepass's sky pixels are never used (the water
        // takes its body colour there): drawn without it.
        const prevTarget = renderer.getRenderTarget();
        renderer.setRenderTarget(refractTarget);
        renderer.clear();
        renderHiding([group, fineMesh, fineUnderside, get(activeTerrain)], () => {
            renderWithoutSky(scene as never, () => renderer.render(scene, cam));
        });
        renderer.setRenderTarget(prevTarget);
    }, { stage: refractionStage });

    onDestroy(() => {
        prepassDepth.on.value = 0;
        fineGeometry.dispose();
        wakeBands.fineBox.value.z = -1;
        offReflection();
        offSize();
        offQuality();
        for (const g of geomBySub.values()) g.dispose();
        flatGeometry.dispose();
        material.dispose();
        underside.dispose();
        textureNormal.dispose();
        textureNormal2.dispose();
        waveBump.dispose();
        fineRipple.dispose();
        refractTarget.dispose();
    });
</script>

<T.Group bind:ref={group} scale={[GROUP_SCALE_XZ, 1, GROUP_SCALE_XZ]}>
    {#each SUBDIVIDED_TILES as tile, i (i)}
        <T.Mesh
            geometry={geometryFor(tile.sub)}
            {material}
            position={[tile.x * TILE_SIZE, 0, tile.z * TILE_SIZE]}
            scale={[tile.scale, 1, tile.scale]}
            renderOrder={COARSE_RENDER_ORDER}
            receiveShadow
        />
    {/each}
    <T.Mesh geometry={flatGeometry} {material} renderOrder={COARSE_RENDER_ORDER} receiveShadow />
    {#each SUBDIVIDED_TILES as tile, i (i)}
        <T.Mesh geometry={geometryFor(tile.sub)} material={underside} visible={undersideOn}
            position={[tile.x * TILE_SIZE, 0, tile.z * TILE_SIZE]} scale={[tile.scale, 1, tile.scale]} renderOrder={COARSE_RENDER_ORDER} />
    {/each}
    <T.Mesh geometry={flatGeometry} material={underside} visible={undersideOn} renderOrder={COARSE_RENDER_ORDER} />
</T.Group>
{#if fineOn}
    <T.Mesh bind:ref={fineMesh} geometry={fineGeometry} {material} renderOrder={FINE_RENDER_ORDER} receiveShadow />
    <T.Mesh bind:ref={fineUnderside} geometry={fineGeometry} material={underside} visible={undersideOn} renderOrder={FINE_RENDER_ORDER} />
{/if}
