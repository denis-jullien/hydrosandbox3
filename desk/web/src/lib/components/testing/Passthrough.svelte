<!-- A stand-in of a layout component in component tests: its children only. -->
<script lang="ts">
    import type { Snippet } from 'svelte';
    let { children }: { children?: Snippet } = $props();
</script>

{@render children?.()}
