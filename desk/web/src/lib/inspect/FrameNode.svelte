<script lang="ts">
	// An open block: a frame around the blocks inside it, with its name and the way back to one block.
	import { getContext } from 'svelte';
	import { ACTIONS, type Actions } from './actions';
	import type { FrameData } from './layout';

	let { data }: { data: FrameData } = $props();
	const actions = getContext<Actions>(ACTIONS);
</script>

<div class="frame">
	<header>
		<span>{data.name}</span>
		<button class="nodrag" onclick={() => actions.toggle(data.name)} title="Show it as one block"
			>◂ close</button
		>
	</header>
</div>

<style>
	.frame {
		width: 100%;
		height: 100%;
		box-sizing: border-box;
		border: 1.5px dashed var(--color-blue-800);
		border-radius: 10px;
		background: color-mix(in srgb, var(--color-blue-800) 4%, transparent);
		font:
			12px/1 ui-monospace,
			SFMono-Regular,
			Menlo,
			Consolas,
			monospace;
	}
	header {
		display: flex;
		justify-content: space-between;
		align-items: center;
		height: 36px;
		padding: 0 12px;
		color: var(--color-blue-800);
		font-weight: 700;
	}
	button {
		cursor: pointer;
		font-weight: 600;
	}
</style>
