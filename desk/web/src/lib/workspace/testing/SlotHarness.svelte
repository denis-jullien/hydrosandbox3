<!-- A dock pane's slot as WorkspaceDock renders it, for portal tests. -->
<script lang="ts">
    import type { Portals } from '../portals';
    let { portals, pane }: { portals: Portals; pane: { id: string; title: string } } = $props();
</script>

<div {@attach portals.slot(pane.id)}>{pane.title}</div>
