<!--
  Scene — the takram Atmosphere sky (physically based sky, sun and moon, clouds, terrain) with the water
  and its effects. The viewer mounts the scene only once the atmosphere runtime has loaded (viewerGate.ts):
  there is no other sky.
-->
<script lang="ts">
    import type { Group } from 'three';
    import Water from './Water.svelte';
    import AtmosphereSky from './AtmosphereSky.svelte';
    import WaterEffects from './WaterEffects.svelte';
    import Underwater from './Underwater.svelte';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';

    let { target, atmosphere }: { target?: Group; atmosphere: AtmosphereRuntime } = $props();
</script>

<AtmosphereSky {atmosphere} {target} />
<WaterEffects {target} {atmosphere} />
<Underwater {target} />
<Water {target} {atmosphere} />
