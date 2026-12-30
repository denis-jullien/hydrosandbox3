<!--
  DiagPane — one diagnostics view as a workspace panel of its own (opened from Panels), drawn only while
  the panel is visible:

    Actuators   /joint_states positions + the load about each axis (/fcs/view/hinges)
    Sensors     /fcs/sensors/<name>: the VN-300 and the A121 radars
    Plant       per-panel aug-state browser (V_vent, Wagner, Sears…)
    Diagnostics the statuses of /diagnostics (DiagnosticsPane)
-->
<script lang="ts">
    import ActuatorsTab from './tabs/ActuatorsTab.svelte';
    import SensorsTab from './tabs/SensorsTab.svelte';
    import PlantTab from './tabs/PlantTab.svelte';
    import DiagnosticsPane from './DiagnosticsPane.svelte';

    let { kind, visible }: { kind: 'actuators' | 'sensors' | 'plant' | 'diagnostics'; visible: boolean } = $props();
</script>

<div class="h-full overflow-auto bg-white p-3 font-sans text-slate-900">
    {#if visible}
        {#if kind === 'actuators'}
            <ActuatorsTab />
        {:else if kind === 'sensors'}
            <SensorsTab />
        {:else if kind === 'diagnostics'}
            <DiagnosticsPane />
        {:else}
            <PlantTab />
        {/if}
    {/if}
</div>
