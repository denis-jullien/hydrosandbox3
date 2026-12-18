<script lang="ts">
    import { Canvas, T } from '@threlte/core';
    import { ContactShadows, Grid, OrbitControls } from '@threlte/extras';
    import BoatModel from './BoatModel.svelte'; // Import your new component

    export let pitch: number = 0;
    export let roll: number = 0;
</script>

<div class="w-full h-full">
    <Canvas>
        <T.PerspectiveCamera makeDefault position={[3, 2, 4]} fov={50}>
            <OrbitControls enableZoom={false} enablePan={false} autoRotate={false} />
        </T.PerspectiveCamera>

        <T.DirectionalLight position={[5, 10, 5]} intensity={1.5} />
        <T.AmbientLight intensity={0.5} />

        <!-- Instantiate the component requiring context here -->
        <BoatModel {pitch} {roll} />

        <ContactShadows opacity={0.6} scale={10} blur={2} far={10} resolution={256} color="#000000" />
        <Grid infiniteGrid sectionColor="#cbd5e1" cellColor="#e2e8f0" fadeDistance={20} />
    </Canvas>
</div>