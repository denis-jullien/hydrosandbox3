<!-- copied from fcs-webgui controller-view d4365cf, src/lib/workspace/testing/ChartStub.svelte -->
<!-- The stand-in of live/plot/Chart.svelte in the component tests (uPlot needs a canvas): it
     keeps its props by the label of its series. -->
<script lang="ts">
  let props: Record<string, unknown> = $props();
  $effect(() => {
    const kept = ((
      globalThis as { __chartProps?: Map<string, Record<string, unknown>> }
    ).__chartProps ??= new Map());
    kept.set(String(props.label), { ...props });
  });
</script>
