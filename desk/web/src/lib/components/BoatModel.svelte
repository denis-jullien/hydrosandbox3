<script lang="ts">
    import { T } from '@threlte/core';
    import { Float, useGltf } from '@threlte/extras';
    import { spring } from 'svelte/motion';

    export let pitch: number = 0;
    export let roll: number = 0;

    const d2r = Math.PI / 180;

    const smoothPitch = spring(0);
    const smoothRoll = spring(0);

    $: smoothPitch.set(pitch * d2r);
    $: smoothRoll.set(roll * d2r);

    // This is now safe because this component will be rendered inside <Canvas>
    const gltf = useGltf('/models/minipoc.glb');
</script>

<T.Group rotation.x={-$smoothPitch} rotation.z={$smoothRoll} position.y={0.5}>
    {#if $gltf}
        <!-- Custom Hull Model -->
        <T.Group scale={2} rotation.z={-Math.PI / 2} rotation.x={-Math.PI / 2} position.z={-2.}>
            <T is={$gltf.scene} />
        </T.Group>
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