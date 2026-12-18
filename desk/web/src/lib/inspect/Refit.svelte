<script lang="ts">
	// Fits the diagram once the pane has its place. A panel is mounted off screen and moved into the
	// dock's slot (workspace/portals), and a tab coming back to the front mounts the diagram again:
	// the fit Svelte Flow makes on mount can run before the pane has its size, and leaves the view on
	// one corner of one block. So it is made again on the next frame and once the move has settled.
	import { useSvelteFlow } from '@xyflow/svelte';
	import { onMount } from 'svelte';

	const { fitView } = useSvelteFlow();
	onMount(() => {
		const frame = requestAnimationFrame(() => fitView());
		const settled = setTimeout(() => fitView(), 250);
		return () => {
			cancelAnimationFrame(frame);
			clearTimeout(settled);
		};
	});
</script>
