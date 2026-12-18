<!--
  The map anchor (stores/mapAnchor.ts; its logic is createAnchorController there), renderless, under
  the Atmosphere sky: set to the boat silently at the first pose, on a location change and on a
  simulator restart; a jump behind the WASTED screen
  (hud/wasted.ts) when the boat is too far from it or on land — the DEM under it (terrain/heightAt.ts)
  more than 2 m above the location's water level, read every 2 s or 50 m with the terrain on — only after
  a water reading since the last anchoring (a location that is itself land never loops).
  ?anchorlimit=<m> (dev) shortens the distance, to see the jump without sailing 15 km; ?anchorjump=<m>
  (dev) offsets the first anchoring by that distance east, to see a real long jump right after load.
-->
<script lang="ts">
    import { useTask } from '@threlte/core';
    import { onDestroy } from 'svelte';
    import { get } from 'svelte/store';
    import type { Matrix4 } from 'three';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import { location } from '$lib/sim/stores/location';
    import { environment } from '$lib/sim/stores/environment';
    import { terrainWaterLevel } from '$lib/sim/terrain/active';
    import { sampleHeightAt } from '$lib/sim/terrain/heightAt';
    import { ANCHOR_LIMIT_M, createAnchorController, mapAnchor, type XZ } from '$lib/sim/stores/mapAnchor';
    import { cancelWasted, triggerWasted } from './hud/wasted';

    // toGeodetic: the runtime's worldToGeodetic (takram loads only through the runtime).
    let { frame, toGeodetic }: { frame: Matrix4; toGeodetic: (frame: Matrix4, p: XZ) => { latDeg: number; lonDeg: number } } = $props();

    const params = new URLSearchParams(globalThis.location?.search ?? '');
    let devOffset = Number(params.get('anchorjump')) || 0;
    const controller = createAnchorController({
        boat: () => {
            const b = poseTracker.latestBoat();
            return b ? { x: b.e, z: -b.n } : null;
        },
        anchor: () => get(mapAnchor),
        setAnchor: (p) => {
            mapAnchor.set(devOffset ? { x: p.x - devOffset, z: p.z } : p);
            devOffset = 0;
        },
        wasted: triggerWasted,
        groundAt: (p) => {
            const g = toGeodetic(frame, p);
            return sampleHeightAt(g.latDeg, g.lonDeg);
        },
        level: () => get(terrainWaterLevel),
        terrainOn: () => get(environment).terrain,
        limit: Number(params.get('anchorlimit')) || ANCHOR_LIMIT_M,
    });

    // A location change puts the boat at the new place (silently, at the next pose).
    $effect(() => {
        void [$location.latitudeDeg, $location.longitudeDeg, $location.altitudeM];
        controller.relocate();
    });

    useTask((delta) => controller.tick(delta));

    onDestroy(cancelWasted);
</script>
