<!--
  BoatModel — the craft of `/fcs/scene` in the attitude widget (vessel/attitude.ts: its own meshes
  and materials, bow to +z), turned by the pitch and the roll (deg). With no vessel yet: a plain
  box hull.
-->
<script lang="ts">
    import { T } from '@threlte/core';
    import { Float } from '@threlte/extras';
    import { spring } from 'svelte/motion';
    import { attitudeModel } from '$lib/vessel/attitude';
    import type { VesselModel } from '$lib/vessel/scene';

    let { pitch = 0, roll = 0, vessel = null }: { pitch?: number; roll?: number; vessel?: VesselModel | null } = $props();

    const d2r = Math.PI / 180;

    const smoothPitch = spring(0);
    const smoothRoll = spring(0);

    $effect(() => { smoothPitch.set(pitch * d2r); });
    $effect(() => { smoothRoll.set(roll * d2r); });

    // A new vessel gets its own widget model; the old one's materials go with it.
    const model = $derived(vessel ? attitudeModel(vessel) : null);
    $effect(() => {
        const m = model;
        return () => m?.dispose();
    });
</script>

<T.Group rotation.x={-$smoothPitch} rotation.z={$smoothRoll} position.y={0.5}>
    {#if model}
        <T is={model.group} />
    {:else}
        <!-- Fallback: Simple Box Hull -->
        <T.Group>
            <T.Mesh position.y={0}>
                <T.BoxGeometry args={[1.5, 0.4, 3]} />
                <T.MeshStandardMaterial color="#0ea5e9" roughness={0.2} metalness={0.5} />
            </T.Mesh>
            <T.Mesh position.z={-1.9} rotation.x={Math.PI / 2}>
                <T.ConeGeometry args={[0.75, 1, 4]} />
                <T.MeshStandardMaterial color="#0284c7" roughness={0.2} />
            </T.Mesh>
            <T.Mesh position.y={0.3} position.z={0.5}>
                <T.BoxGeometry args={[1, 0.4, 1]} />
                <T.MeshStandardMaterial color="#334155" />
            </T.Mesh>
        </T.Group>
    {/if}

    <Float floatIntensity={0.2} floatingRange={[-0.05, 0.05]} />
</T.Group>
