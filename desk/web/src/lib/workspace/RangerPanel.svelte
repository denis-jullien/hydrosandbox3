<!-- RangerPanel — the time window: the Height card's history, the plots' shared range selected on it;
     drawn only while visible. -->
<script lang="ts">
    import Ranger from '$lib/components/Ranger.svelte';
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import { plotView } from './plotView';
    import { chartData } from './plotGroup';

    let { visible }: { visible: boolean } = $props();
</script>

<div class="h-full w-full overflow-hidden bg-white">
    <Ranger active={visible} data={chartData([$graphConfig.stats.height], $telemetry.data)} viewRange={$plotView.range} onChange={plotView.pick} />
</div>
