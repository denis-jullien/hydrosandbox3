<script lang="ts">
	// Svelte Flow as a component test needs it: every node and edge drawn by its own component, with
	// no canvas, no measuring and no viewport. A click on a node is told as Svelte Flow tells it.
	import type { Edge, Node } from '@xyflow/svelte';
	import type { Component, Snippet } from 'svelte';

	let {
		nodes = $bindable(),
		edges = $bindable(),
		nodeTypes,
		edgeTypes,
		onnodeclick,
		children
	}: {
		nodes: Node[];
		edges: Edge[];
		// eslint-disable-next-line @typescript-eslint/no-explicit-any
		nodeTypes: Record<string, Component<any>>;
		// eslint-disable-next-line @typescript-eslint/no-explicit-any
		edgeTypes: Record<string, Component<any>>;
		onnodeclick?: (event: { node: Node }) => void;
		children?: Snippet;
		[other: string]: unknown;
	} = $props();
</script>

<div data-flow>
	{#each nodes as node (node.id)}
		{@const Drawn = nodeTypes[node.type!]}
		<div data-node={node.id} role="presentation" onclick={() => onnodeclick?.({ node })}>
			<Drawn data={node.data} />
		</div>
	{/each}
	<svg>
		{#each edges as edge (edge.id)}
			{@const Drawn = edgeTypes[edge.type!]}
			<Drawn id={edge.id} data={edge.data} />
		{/each}
	</svg>
	{@render children?.()}
</div>
