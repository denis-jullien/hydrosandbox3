<!--
  WorkspaceDrawers — the side drawer open, if any (stores/drawers): Configure Graphs or the graphics
  settings. Non-modal: the workspace behind stays live and usable, so every change shows as it is made.
-->
<script lang="ts">
    import SideDrawer from '$lib/components/SideDrawer.svelte';
    import GraphConfigEditor from '$lib/components/GraphConfigEditor.svelte';
    import GraphicsPanel from '$lib/sim/components/hud/GraphicsPanel.svelte';
    import { drawers } from '$lib/stores/drawers';
</script>

{#if $drawers.open === 'graphs'}
    <SideDrawer title="Graph Configuration" onClose={drawers.close}><GraphConfigEditor /></SideDrawer>
{:else if $drawers.open === 'graphics'}
    <SideDrawer title="Graphics" onClose={drawers.close}><GraphicsPanel /></SideDrawer>
{/if}
