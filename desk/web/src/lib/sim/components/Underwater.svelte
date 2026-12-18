<!--
  Underwater — the per-frame underwater state (underwater/hooks.ts): whether the camera is near or below the
  water (the path runs), the local water level and slope under it and the camera floor. Runs in
  the main stage, before the render.
-->
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { get } from 'svelte/store';
    import { sea } from '$lib/waves/store';
    import { waterHeight } from '$lib/waves/surface';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import { waterEffects } from '$lib/sim/stores/waterEffects';
    import { onDestroy } from 'svelte';
    import { resetUnderwater, updateUnderwater } from '$lib/sim/underwater/hooks';
    import { undersideComponents, undersideWarp } from '$lib/sim/underwater/underside';
    import type { Group } from 'three';

    let { target }: { target?: Group } = $props();
    const { camera } = useThrelte();
    const SLOPE_DX = 0.025;

    useTask(() => {
        const cam = camera.current;
        if (!cam) return;
        cam.updateMatrixWorld();
        const x = cam.matrixWorld.elements[12], y = cam.matrixWorld.elements[13], z = cam.matrixWorld.elements[14];
        const s = get(sea);
        const t = poseTracker.currentSimT();
        const cx = target?.position.x ?? 0, cz = target?.position.z ?? 0;
        const local = waterHeight(s, x, z, t, cx, cz);
        // The slope at the camera (central differences over 5 cm): the lens test's plane.
        const sx = (waterHeight(s, x + SLOPE_DX, z, t, cx, cz) - waterHeight(s, x - SLOPE_DX, z, t, cx, cz)) / (2 * SLOPE_DX);
        const sz = (waterHeight(s, x, z + SLOPE_DX, t, cx, cz) - waterHeight(s, x, z - SLOPE_DX, t, cx, cz)) / (2 * SLOPE_DX);
        const fx = get(waterEffects);
        undersideWarp.value = fx.surfaceWarp;
        undersideComponents.ripples.value = fx.below.ripples ? 1 : 0;
        undersideComponents.glints.value = fx.below.glints ? 1 : 0;
        undersideComponents.mirror.value = fx.below.mirror ? 1 : 0;
        updateUnderwater({ camY: y, localWater: local, slope: [sx, sz], seabed: fx.seabed, seabedDepth: fx.seabedDepthM });
    });

    onDestroy(resetUnderwater);
</script>
