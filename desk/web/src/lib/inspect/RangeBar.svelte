<script lang="ts">
	// A value in its range: a track from the low bound to the high one and a mark where the value
	// sits, red when it is outside; a second, round mark for the live value when there is one.
	// Nothing is drawn where a side has no bound, and no mark without a value.
	import { position } from './point';

	let {
		low,
		high,
		value,
		live = null
	}: {
		low: number | null;
		high: number | null;
		value: number | null;
		live?: number | null;
	} = $props();
	const mark = $derived(position(low, high, value));
	const now = $derived(position(low, high, live));
	const percent = (at: number) => `${Math.round(at * 100)} %`;
</script>

{#if mark || now}
	<span
		class="track"
		title={[
			mark && `design ${mark.outside ? 'outside its range' : percent(mark.at)}`,
			now && `live ${now.outside ? 'outside its range' : percent(now.at)}`
		]
			.filter(Boolean)
			.join(', ')}
	>
		{#if mark}<span class="mark" class:outside={mark.outside} style:left="{mark.at * 100}%"
			></span>{/if}
		{#if now}<span class="live" class:outside={now.outside} style:left="{now.at * 100}%"
			></span>{/if}
	</span>
{/if}

<style>
	.track {
		position: relative;
		display: inline-block;
		width: var(--range-bar, 96px); /* a narrow table asks for less */
		flex: none;
		height: 6px;
		border-radius: 3px;
		background: var(--color-slate-200);
		vertical-align: middle;
	}
	.mark {
		position: absolute;
		top: -3px;
		width: 3px;
		height: 12px;
		margin-left: -1.5px;
		border-radius: 1px;
		background: var(--color-blue-800);
	}
	.live {
		position: absolute;
		top: -2px;
		width: 10px;
		height: 10px;
		margin-left: -5px;
		border-radius: 5px;
		background: var(--color-amber-500);
		border: 1.5px solid var(--color-white);
		transition: left 80ms linear;
	}
	.outside {
		background: var(--color-red-700);
	}
</style>
