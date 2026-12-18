<script lang="ts">
	// One block of a diagram: its name and type, and a row per port, inputs left and outputs right,
	// each with its handle. Row heights are fixed (layout.ts sizes and places the block from them).
	// A command or a setpoint port has a slot for its live value, the same width shown or not, so a
	// value never moves anything; the MPC's header says where its command came from. What a block is
	// made of is the Inspector's to show.
	import { Handle, Position } from '@xyflow/svelte';
	import { getContext } from 'svelte';
	import { ACTIONS, type Actions } from './actions';
	import { marked, pointed, selection, shownDocument } from './documentStore';
	import { quantity } from './format';
	import {
		flowColour,
		HEADER,
		PADDING,
		portY,
		roleColour,
		ROW,
		SLOT,
		type BlockData
	} from './layout';
	import { live } from './live';
	import { LIVE_FLOWS, liveValue } from './stepStore';
	import type { Port } from './types';

	let { data }: { data: BlockData } = $props();
	const actions = getContext<Actions>(ACTIONS);
	const block = $derived(data.block);
	const rows = $derived(Math.max(block.inputs.length, block.outputs.length));
	const point = (signal: Port | null) => pointed.update((p) => ({ ...p, signal }));
	const step = $derived($live.step);
	/** The MPC's last answer when it is not a plan it accepted. */
	const fallback = $derived(
		block.role === 'mpc' && step && (!step.accepted || step.noCommand)
			? step.noCommand || step.source
			: null
	);
	const shown = (port: Port): string => {
		const value = step ? liveValue(step, port, $shownDocument?.document.model.states) : null;
		return value === null ? '' : quantity(value, port.unit, 1e-12, SLOT)[0];
	};
	const unitOf = (port: Port) => (port.unit ? quantity(0, port.unit)[1] : '');
</script>

{#snippet label(port: Port | undefined, side: 'in' | 'out')}
	<span
		role="presentation"
		class="port {side}"
		class:carried={port && marked($pointed.signal, port)}
		style:color={flowColour(port?.flow ?? 'signal')}
		title={port ? `${port.flow}${unitOf(port) ? `, ${unitOf(port)}` : ''}` : undefined}
		onmouseenter={() => port && point(port)}
		onmouseleave={() => point(null)}
	>
		{#if port && LIVE_FLOWS.has(port.flow) && side === 'out'}<span
				class="slot"
				style:width="{SLOT}ch">{shown(port)}</span
			>{/if}
		<span>{port?.name ?? ''}</span>
		{#if port && LIVE_FLOWS.has(port.flow) && side === 'in'}<span
				class="slot"
				style:width="{SLOT}ch">{shown(port)}</span
			>{/if}
	</span>
{/snippet}

<div
	class="block"
	class:selected={$selection === block.name}
	class:pointed={$pointed.block === block.name}
	style:--row="{ROW}px"
	style:--pad="{PADDING}px"
>
	<header
		style:height="{HEADER}px"
		style:background={fallback ? 'var(--color-red-700)' : roleColour(block.role)}
	>
		<span class="name">{block.name}</span>
		{#if data.holds}
			<button
				class="nodrag"
				onclick={() => actions.toggle(block.name)}
				title="Show the {data.holds} blocks inside">open ▸</button
			>
		{:else if fallback}
			<span class="type" title={fallback}>{step?.noCommand ? 'no command' : step?.source}</span>
		{:else}
			<span class="type">{block.role === 'mpc' && step ? step.source : block.type}</span>
		{/if}
	</header>

	{#each { length: rows } as _, i (i)}
		<div class="row">
			{@render label(block.inputs[i], 'in')}
			{@render label(block.outputs[i], 'out')}
		</div>
	{/each}
	{#if data.holds}<div class="row holds">{data.holds} parts</div>{/if}

	{#each block.inputs as port, i (port.name)}
		<Handle
			type="target"
			position={Position.Left}
			id="in:{port.name}"
			isConnectable={false}
			style="top: {portY(i)}px; background: {flowColour(port.flow)};"
		/>
	{/each}
	{#each block.outputs as port, i (port.name)}
		<Handle
			type="source"
			position={Position.Right}
			id="out:{port.name}"
			isConnectable={false}
			style="top: {portY(i)}px; background: {flowColour(port.flow)};"
		/>
	{/each}
</div>

<style>
	.block {
		width: 100%;
		height: 100%;
		box-sizing: border-box;
		overflow: hidden;
		border: 1px solid var(--color-slate-300);
		border-radius: 6px;
		background: var(--color-white);
		box-shadow: 0 1px 2px color-mix(in srgb, var(--color-slate-900) 12%, transparent);
		font:
			12px/1 ui-monospace,
			SFMono-Regular,
			Menlo,
			Consolas,
			monospace;
		color: var(--color-slate-800);
		cursor: pointer;
	}
	.selected {
		outline: 2px solid var(--color-blue-600);
		outline-offset: 1px;
	}
	.pointed {
		box-shadow: 0 0 0 3px var(--color-amber-500);
	}
	.carried {
		text-decoration: underline;
		text-decoration-thickness: 2px;
	}
	header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: 0 var(--pad);
		color: var(--color-white);
	}
	.name {
		font-weight: 700;
	}
	.type {
		opacity: 0.8;
	}
	header button {
		color: var(--color-white);
		opacity: 0.9;
		cursor: pointer;
	}
	.row {
		display: flex;
		justify-content: space-between;
		height: var(--row);
		line-height: var(--row);
		padding: 0 var(--pad);
		white-space: pre;
		font-weight: 600;
	}
	.port {
		display: inline-flex;
		gap: 1ch;
	}
	.slot {
		display: inline-block;
		overflow: hidden;
		color: var(--color-slate-900);
		font-weight: 400;
		text-align: right;
	}
	.in .slot {
		text-align: left;
	}
	.holds {
		color: var(--color-slate-500);
		font-weight: 400;
	}
</style>
