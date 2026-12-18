<!-- Chart's stand-in in component tests (uPlot needs a canvas): records its props. -->
<script lang="ts">
    let props: Record<string, unknown> = $props();
    $effect(() => {
        (globalThis as { __chartProps?: Record<string, unknown> }).__chartProps = { ...props };
    });
</script>
