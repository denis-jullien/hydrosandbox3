<script lang="ts">
	// A wire as Svelte Flow's BaseEdge is given it: its path and its style.
	let { id, path, style }: { id: string; path: string; style?: string } = $props();
</script>

<path data-edge={id} d={path} {style} />
