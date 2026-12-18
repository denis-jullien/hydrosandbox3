<script lang="ts">
	// What a pane says where its content could not be drawn (a `svelte:boundary` caught the error):
	// the reason, and a way to draw it again. A document the parser passed should not come to this.
	let { error, reset }: { error: unknown; reset: () => void } = $props();
</script>

<div class="p-3 text-xs text-red-700" role="alert">
	<p>This could not be drawn: {error instanceof Error ? error.message : String(error)}</p>
	<button class="mt-1 rounded border border-red-300 px-2 py-0.5 hover:bg-red-50" onclick={reset}
		>Try again</button
	>
</div>
