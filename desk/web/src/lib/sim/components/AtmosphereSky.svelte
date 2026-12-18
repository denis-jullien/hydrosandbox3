<!--
  AtmosphereSky — takram atmosphere: sky background + sky environment (reflections / sky light),
  AtmosphereLight (sun, shadows as before, castShadow never toggled), frame from the location,
  sun/moon/stars from the effective sun. Takram clouds (created on demand) follow the cloud preset /
  coverage / quality and drift with the sea; their beer shadow maps shade the sun on the materials, and
  their environment (sky + clouds) replaces the sky environment once loaded. Streamed terrain
  (Terrain) around the location when enabled. The water's mirror (the terrain and the boat) while the
  reflection feature is on. The sun's shadow box fitted to the vessel.
-->
<script lang="ts">
    import { useStage, useTask, useThrelte } from '@threlte/core';
    import { onDestroy, untrack } from 'svelte';
    import { Object3D, Vector3, type Group, type Texture } from 'three';
    import { resetUnderwater, setUnderwaterSky, underwater } from '$lib/sim/underwater/hooks';
    import { base } from '$app/paths';
    import type { AtmosphereRuntime, CloudsHandle } from '$lib/sim/atmosphere/runtime';
    import { guardedCloudsFrame, takramCloudsActive, takramCloudsUnavailable } from '$lib/sim/atmosphere/cloudsState';
    import { cloudsEnabled } from '$lib/sim/atmosphere/clouds/layers';
    import { takramShadow } from '$lib/sim/clouds/shadowSample';
    import { CLOUD_DRIFT_MPS, windDirection } from '$lib/sim/clouds/wind';
    import { environment } from '$lib/sim/stores/environment';
    import { sea } from '$lib/waves/store';
    import { location } from '$lib/sim/stores/location';
    import { effectiveSun } from '$lib/sim/stores/effectiveSun';
    import { qualitySettings, renderQuality } from '$lib/sim/stores/renderQuality';
    import { applyShadowMapSize } from '$lib/sim/skyControl';
    import { sunDirection } from '$lib/sim/sun';
    import Terrain from './Terrain.svelte';
    import MapAnchor from './MapAnchor.svelte';
    import { anchorFrame, mapAnchor } from '$lib/sim/stores/mapAnchor';
    import { activeTerrain } from '$lib/sim/terrain/active';
    import { createWaterReflection, lightMirrorLayers, type WaterReflection } from '$lib/sim/effects/waterReflection';
    import { waterReflection } from '$lib/sim/effects/reflectionState';
    import { renderFeatures } from '$lib/sim/stores/renderFeatures';
    import { createShadowFitter, shadowOnceAFrame } from '$lib/sim/shadowFit';
    import { sunShadow } from '$lib/sim/effects/fluid/sprayOptics';

    let { atmosphere, target }: { atmosphere: AtmosphereRuntime; target?: Group } = $props();
    // The runtime is fixed for this component's life (Scene remounts it on a sky-mode switch).
    const runtime = untrack(() => atmosphere);
    const { scene, camera, renderer, mainStage, renderStage } = useThrelte();

    const light = runtime.createLight(100);
    light.castShadow = true;
    light.indirect.value = false;                       // sky light comes from skyEnvironment
    light.shadow.bias = -0.0003;
    light.shadow.normalBias = 0.05;
    Object.assign(light.shadow.camera, { near: 30, far: 200, left: -30, right: 30, top: 30, bottom: -30 });
    light.shadow.camera.updateProjectionMatrix();
    const lightTarget = new Object3D();
    light.target = lightTarget;
    // Moonlight (takram scales it ~2.5e-6 of the sun): lets the real-time night show the sea and
    // the vessel under the moon. No shadows; indirect off like the sun (sky light via skyEnvironment).
    const moonLight = runtime.createLight(100, 'moon');
    moonLight.indirect.value = false;
    moonLight.target = lightTarget;
    // The water's mirror renders the terrain's and the vessel's layers: the sun and moon light them there too.
    lightMirrorLayers(light);
    lightMirrorLayers(moonLight);
    scene.add(light, moonLight, lightTarget);
    // No scene background: the aerial perspective paints the sky wherever the depth is far (takram's
    // AerialPerspectiveNode, its own sky node), and the water's refraction and mirror skip it — drawn, it
    // was overwritten (≈ 0.45 ms of the main pass at 2282×1352).
    // takram's sky environment until the clouds' own (sky + clouds) is ready; retired after the frame
    // that swaps it out (the current frame may still render with it).
    let skyEnv: { dispose(): void } | null = runtime.skyEnvironment() as never;
    scene.environmentNode = skyEnv as never;
    // The underwater view shows the sky through the surface: takram's environment cube (its node keeps it in
    // `renderTarget`), then the clouds' own (crossfaded every frame, below).
    const skyCube = (n: unknown) => (n as { renderTarget: { texture: Texture } }).renderTarget.texture;
    setUnderwaterSky(skyCube(skyEnv));
    const retireSkyEnv = () => {
        const n = skyEnv;
        skyEnv = null;
        if (n) setTimeout(() => n.dispose(), 0);
    };
    // The location sits at the map anchor (stores/mapAnchor.ts: the boat's start, moved by a jump when
    // it sails too far or onto land), not at the simulator's origin.
    const frame = $derived(anchorFrame(runtime.worldToECEF($location.latitudeDeg, $location.longitudeDeg, $location.altitudeM), $mapAnchor));
    const sunECEF = new Vector3();
    const moonECEF = new Vector3();
    const sunWorld = new Vector3();
    $effect(() => {
        const m = frame;
        runtime.setFrame(m);
        const s = $effectiveSun;
        sunWorld.fromArray(sunDirection(s.elevationDeg, s.azimuthDeg));
        runtime.setSun(runtime.worldDirToECEF(m, sunWorld.clone(), sunECEF));
        runtime.setMoon(s.moon ? runtime.worldDirToECEF(m, new Vector3(...sunDirection(s.moon.elevationDeg, s.moon.azimuthDeg)), moonECEF) : null);
    });
    $effect(() => void applyShadowMapSize(light.shadow, $qualitySettings.shadowMapSize));

    // The water's mirror (the terrain and the boat), while the reflection feature is on (Medium / High,
    // the device permitting): created and disposed with the switch, tracked each frame.
    let reflection: WaterReflection | null = null;
    function setReflection(on: boolean): void {
        if (on && !reflection) {
            reflection = createWaterReflection(scene);
            waterReflection.set(reflection);
        } else if (!on && reflection) {
            waterReflection.set(null);
            reflection.dispose();
            reflection = null;
        }
    }
    const reflectionOn = $derived($renderFeatures.reflection);
    $effect(() => {
        const on = reflectionOn;
        untrack(() => setReflection(on));
    });

    // The sun's shadow box fitted to the vessel (sharper self-shadows), snapped to its texels.
    const shadowFitter = createShadowFitter();
    useTask(() => {
        sunShadow.light = light;                  // the spray's shadow reads this sun's map
        underwater.sunDir.value.copy(sunWorld);   // the glints seen from below
        const cam = camera.current;
        if (cam) runtime.setCamera(cam);
        if (cam) reflection?.track(cam);
        if (target && !shadowFitter.update(light, lightTarget, target, sunWorld)) lightTarget.position.copy(target.position);
        shadowOnceAFrame(light.shadow);
    });

    // Takram clouds: built once their textures load; failure leaves the sky clear with a card note.
    let clouds = $state.raw<CloudsHandle | null>(null);
    let destroyed = false;
    runtime.createClouds(`${base}/takram-clouds`).then(
        (h) => {
            if (destroyed) return;
            clouds = h;
            scene.environmentNode = h.environmentNode as never;   // sky + clouds from now on
            setUnderwaterSky(h.environmentTexture);
            retireSkyEnv();
            takramCloudsUnavailable.set(false);
        },
        (e) => {
            if (destroyed) return;
            console.error('[atmosphere] takram clouds unavailable', e);
            takramCloudsUnavailable.set(true);
        },
    );
    // Clouds dropped (a failing clouds frame here, or their composite failing in the pipeline): this
    // sky owns what depends on them — takram's sky environment back, stores cleared, card note.
    const offDropped = runtime.onCloudsDropped(() => {
        if (!clouds) return;
        clouds = null;
        skyEnv = runtime.skyEnvironment() as never;
        scene.environmentNode = skyEnv as never;
        setUnderwaterSky(skyCube(skyEnv));
        takramCloudsActive.set(false);
        takramShadow.enabled.value = 0;
        takramCloudsUnavailable.set(true);
    });
    function dropClouds(e: unknown) {
        console.error('[atmosphere] takram clouds failed', e);
        runtime.dropClouds();
    }
    const cloudSettings = $derived({
        preset: $environment.clouds,
        coverage: $environment.cloudCoverage,
        quality: $renderQuality,
        windDirWorld: windDirection($sea),
        windSpeed: CLOUD_DRIFT_MPS,
    });
    $effect(() => {
        const s = cloudSettings;
        clouds?.setSettings(s);
        takramCloudsActive.set(clouds !== null && cloudsEnabled(s.preset));
    });
    // The clouds stop at the terrain (clouds in front of the mountains, hidden behind them).
    $effect(() => {
        const c = clouds;
        c?.setOccluder($activeTerrain);
        return () => c?.setOccluder(null);
    });
    // After the vessel/camera update, before the canvas render (the water's refraction prepass then
    // reads a fresh cloud shadow).
    const cloudsStage = useStage('takram-clouds', { after: mainStage, before: renderStage });
    useTask((delta) => {
        const cam = camera.current;
        const c = clouds;
        if (c && cam) guardedCloudsFrame(() => c.update(renderer as never, cam, sunWorld, Math.min(delta, 0.1)), dropClouds);
        // The sky the underwater view shows through the surface: crossfaded at each refresh of the cube.
        if (c) setUnderwaterSky(c.environmentTexture, c.environmentPrevious, c.environmentFade);
    }, { stage: cloudsStage });

    onDestroy(() => {
        resetUnderwater();
        destroyed = true;
        if (sunShadow.light === light) sunShadow.light = null;
        setReflection(false);
        offDropped();
        clouds?.deactivate();
        takramCloudsActive.set(false);
        takramShadow.enabled.value = 0;
        scene.remove(light, moonLight, lightTarget);
        light.dispose();
        moonLight.dispose();
        scene.backgroundNode = null;
        scene.environmentNode = null;
        retireSkyEnv();
    });
</script>

<MapAnchor {frame} toGeodetic={runtime.worldToGeodetic} />

{#if $environment.terrain}
    <Terrain {frame} atmosphere={runtime} />
{/if}
