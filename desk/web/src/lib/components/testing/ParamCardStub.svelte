<!-- A stand-in of ParamCard in component tests: the id and the title of its source. -->
<script lang="ts">
    let { source }: { source: { id: string; title: string } } = $props();
</script>

<div data-testid="param-card" data-source={source.id}>{source.title}</div>
