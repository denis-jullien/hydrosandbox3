<script lang="ts">
	// A port's handle, where Svelte Flow would hang a wire.
	let { id, type }: { id: string; type: string; [other: string]: unknown } = $props();
</script>

<span data-handle={id} data-type={type}></span>
