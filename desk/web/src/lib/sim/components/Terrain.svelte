<!--
  Terrain — streamed real terrain around the location (terrain/terrainLayer.ts) under the Atmosphere
  sky: placed in the local frame, re-levelled on a location change, streamed for the camera each
  frame, the lake-bed discard centred on the camera (the water follows the vessel it orbits).
  The source (Graphics → terrain: open data | Google 3D) picks the layer; a failed Google key falls back to
  the open data until the token changes.
-->
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { untrack } from 'svelte';
    import type { Matrix4 } from 'three';
    import { TerrainLayer } from '$lib/sim/terrain/terrainLayer';
    import { GoogleTilesLayer } from '$lib/sim/terrain/googleTilesLayer';
    import { googleFailedKey } from '$lib/sim/terrain/googleState';
    import { terrainUniforms, type LuminanceTransfer } from '$lib/sim/terrain/material';
    import { everyNth } from '$lib/sim/frameCadence';
    import { location } from '$lib/sim/stores/location';
    import { terrainLayerKind, terrainSource } from '$lib/sim/stores/terrainSource';
    import { activeTerrain } from '$lib/sim/terrain/active';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';

    let { frame, atmosphere }: { frame: Matrix4; atmosphere: AtmosphereRuntime } = $props();
    const { scene, camera, renderer } = useThrelte();
    // The runtime is fixed for the viewer's life (loaded once, before the scene mounts).
    const transfer = untrack(() => atmosphere).luminanceTransfer as LuminanceTransfer;

    // A token that failed (rejected, no session: the layer marks it) mounts the open data until the
    // token changes.
    const kind = $derived(terrainLayerKind($terrainSource.source, $terrainSource.token, $googleFailedKey === $terrainSource.token));
    const token = $derived($terrainSource.token);

    type Layer = TerrainLayer | GoogleTilesLayer;
    let layer: Layer | null = null;
    // The layer the source names: made, placed (frame, location), shown; disposed when it changes.
    $effect(() => {
        const next: Layer = kind === 'google' ? new GoogleTilesLayer(token, { transfer }) : new TerrainLayer(transfer);
        layer = next;
        scene.add(next.group);
        activeTerrain.set(next.group);
        untrack(() => {
            next.setFrame(frame);
            const l = $location;
            next.setLocation(l.latitudeDeg, l.longitudeDeg, l.altitudeM);
        });
        return () => {
            activeTerrain.set(null);
            next.dispose();
            if (layer === next) layer = null;
        };
    });
    // The frame (it moves with the map anchor) re-places the terrain at once; the location re-levels it.
    $effect(() => layer?.setFrame(frame));
    $effect(() => {
        const l = $location;
        untrack(() => layer?.setLocation(l.latitudeDeg, l.longitudeDeg, l.altitudeM));
    });

    // The tiles' traversal every 2nd frame (≈ 1.5 ms of a frame's CPU at the error target 4 px on a large
    // screen): tiles stream and show at most a frame later; their fades are timed (frameCadence.ts).
    const traverseDue = everyNth(2, 1);
    useTask(() => {
        const cam = camera.current;
        if (!cam || !layer) return;
        cam.getWorldPosition(terrainUniforms.centre.value);
        if (traverseDue()) layer.update(cam, renderer as never);
    });
</script>
