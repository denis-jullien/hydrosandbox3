<!--
  DiagPane — one diagnostics view as a workspace panel of its own (opened from Panels), drawn only while
  the panel is visible:

    Actuators   /joint_states positions + per-flap LL hinge torque
    Sensors     /fcs/vn300 IMU + A121 radar ranges
    Plant       per-panel aug-state browser (V_vent, Wagner, Sears…)
-->
<script lang="ts">
    import ActuatorsTab from './tabs/ActuatorsTab.svelte';
    import SensorsTab from './tabs/SensorsTab.svelte';
    import PlantTab from './tabs/PlantTab.svelte';

    let { kind, visible }: { kind: 'actuators' | 'sensors' | 'plant'; visible: boolean } = $props();
</script>

<div class="h-full overflow-auto bg-white p-3 font-sans text-slate-900">
    {#if visible}
        {#if kind === 'actuators'}
            <ActuatorsTab />
        {:else if kind === 'sensors'}
            <SensorsTab />
        {:else}
            <PlantTab />
        {/if}
    {/if}
</div>
