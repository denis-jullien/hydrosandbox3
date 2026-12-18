<!--
  ControllerPanel — the controller's diagram: the setpoints, the measured state, the observer and the
  MPC around the craft, which opens onto its parts. A click selects a block for the Inspector. The
  document is the running controller's (its latched topic), or a file the user opens or drops here.
  The strip says how what is on show stands to the controller and what the last tick did; the ports
  carry the live commands and setpoints; the band under it is the last 60 s of ticks, and a click on
  it holds the whole view (here and in the Inspector) on that tick until Resume. Drawn, and subscribed, only while the panel is visible;
  blocks do not take the keyboard (a click here must not stop the arrow keys steering). What cannot
  be drawn says why in place of the diagram.
-->
<script lang="ts">
	import { Background, Controls, SvelteFlow, type Edge, type Node } from '@xyflow/svelte';
	import '@xyflow/svelte/dist/style.css';
	import { setContext } from 'svelte';
	import { ACTIONS, type Actions } from './actions';
	import BlockNode from './BlockNode.svelte';
	import {
		openFailure,
		openFile,
		runningDocument,
		selection,
		showRunning,
		shownDocument
	} from './documentStore';
	import { number, time } from './format';
	import FrameNode from './FrameNode.svelte';
	import HistoryStrip from './HistoryStrip.svelte';
	import { holders, layout } from './layout';
	import { freeze, live, snapshot, watchDocument, watchSteps } from './live';
	import PaneFailure from './PaneFailure.svelte';
	import Refit from './Refit.svelte';
	import RouteEdge from './RouteEdge.svelte';

	let { visible }: { visible: boolean } = $props();
	const nodeTypes = { block: BlockNode, frame: FrameNode };
	const edgeTypes = { route: RouteEdge };

	let closed = $state.raw<ReadonlySet<string>>(new Set());
	let nodes = $state.raw<Node[]>([]);
	let edges = $state.raw<Edge[]>([]);
	let laidOut = $state(''); // the id of the document the nodes are of
	let failure = $state('');
	let dropping = $state(false);
	let picker: HTMLInputElement;

	const shown = $derived($shownDocument);
	const standing = $derived($live.standing);
	const step = $derived($live.step);
	const held = $derived($live.held);

	/** The held tick as a file, for the exporter's --at. */
	function save() {
		if (!step) return;
		const link = document.createElement('a');
		link.href = URL.createObjectURL(new Blob([snapshot(step)], { type: 'application/json' }));
		link.download = `snapshot-${shown?.document.name.replaceAll('/', '-') ?? 'controller'}-step-${step.step}.json`;
		link.click();
		URL.revokeObjectURL(link.href);
	}
	setContext<Actions>(ACTIONS, {
		toggle: (holder) => {
			const next = new Set(closed);
			if (!next.delete(holder)) next.add(holder);
			closed = next;
		}
	});

	$effect(() => watchDocument()); // from the mount on: it is sent once (see `watchDocument`)
	$effect(() => {
		if (visible) return watchSteps();
	});

	// a new document starts with every holder shut: the craft is one block
	let shutFor = '';
	$effect(() => {
		if (shown && shown.document.id !== shutFor) {
			shutFor = shown.document.id;
			closed = new Set(holders(shown.document.diagram));
		}
	});

	// placed once per document and set of shut blocks, and only while someone looks
	const placed = new Map<string, { nodes: Node[]; edges: Edge[] }>();
	$effect(() => {
		if (!visible || !shown || shown.document.id !== shutFor) return;
		const { id, diagram } = shown.document;
		const key = `${id}|${[...closed].sort().join('|')}`;
		const show = (found: { nodes: Node[]; edges: Edge[] }) => {
			nodes = found.nodes;
			edges = found.edges;
			laidOut = id;
		};
		failure = '';
		const cached = placed.get(key);
		if (cached) return show(cached);
		let stale = false;
		layout(diagram, closed)
			.then((found) => {
				placed.set(key, found);
				if (!stale) show(found);
			})
			.catch((error) => {
				if (!stale) failure = String(error);
			});
		return () => (stale = true);
	});

	function dropped(event: DragEvent) {
		event.preventDefault();
		dropping = false;
		const file = event.dataTransfer?.files[0];
		if (file) openFile(file);
	}
</script>

<div
	class="flex h-full w-full flex-col bg-slate-50 text-slate-900"
	class:ring-2={dropping}
	class:ring-blue-500={dropping}
	role="region"
	aria-label="Controller diagram"
	ondragover={(event) => {
		event.preventDefault();
		dropping = true;
	}}
	ondragleave={() => (dropping = false)}
	ondrop={dropped}
>
	<div
		class="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-slate-200 bg-white px-3 py-1.5 text-xs"
	>
		{#if shown}
			<span class="font-semibold">{shown.document.name}</span>
			<span class="text-slate-500">{shown.document.kind}</span>
			<span
				class="font-mono text-slate-400"
				title="What was declared: the model, the controller, the diagram">{shown.document.id}</span
			>
			{#if shown.source.kind === 'file'}<span
					class="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600"
					title={shown.source.name}>file</span
				>{/if}
		{:else}
			<span class="text-slate-500">No controller document.</span>
		{/if}

		{#if standing.kind === 'live'}
			<span class="rounded bg-emerald-100 px-1.5 py-0.5 font-semibold text-emerald-800">live</span>
		{:else if standing.kind === 'silent'}
			<span
				class="rounded bg-amber-100 px-1.5 py-0.5 text-amber-800"
				title="Wall clock: the controller runs on simulation time"
				>no steps for {standing.seconds} s</span
			>
		{:else if standing.kind === 'other'}
			<span class="rounded bg-amber-100 px-1.5 py-0.5 text-amber-800"
				>steps belong to another document</span
			>
		{:else if standing.kind === 'waiting'}
			<span class="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600"
				>waiting for the controller</span
			>
		{/if}

		{#if step}
			{#if held}
				<span
					class="rounded bg-slate-800 px-1.5 py-0.5 font-semibold text-white"
					title="The view is held on this tick">held</span
				>
			{/if}
			<span class="font-mono text-slate-500">t {time(step.time)} s</span>
			{#if step.noCommand}
				<span class="rounded bg-red-100 px-1.5 py-0.5 text-red-800" title={step.noCommand}
					>no command</span
				>
			{:else if step.source}
				<span
					class="rounded px-1.5 py-0.5"
					class:bg-emerald-50={step.accepted}
					class:text-emerald-800={step.accepted}
					class:bg-red-100={!step.accepted}
					class:text-red-800={!step.accepted}
				>
					{step.source}{step.accepted ? '' : ` (status ${step.status})`}
				</span>
				<span class="font-mono text-slate-500">{number(step.solveTime * 1e3)} ms</span>
			{/if}
		{/if}

		<span class="ml-auto flex gap-2">
			{#if held}
				<button
					class="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
					onclick={save}
					title="The state and controls of this tick, for the exporter's --at">Save snapshot</button
				>
				<button
					class="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
					onclick={() => freeze(null)}
					title="Follow the controller again">Resume</button
				>
			{/if}
			{#if $runningDocument && shown?.source.kind === 'file'}
				<button
					class="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
					onclick={showRunning}
					title="Show the running controller's document">Running</button
				>
			{/if}
			<button
				class="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
				onclick={() => picker.click()}>Open…</button
			>
		</span>
		<input
			bind:this={picker}
			type="file"
			accept="application/json,.json"
			class="hidden"
			onchange={(event) => {
				const file = event.currentTarget.files?.[0];
				if (file) openFile(file);
				event.currentTarget.value = ''; // the same file again is a change too
			}}
		/>
	</div>
	{#key shown?.document.id}
		<svelte:boundary>
			{#if visible && (standing.kind === 'live' || standing.kind === 'silent')}<HistoryStrip />{/if}
			{#if $openFailure || failure}
				<div class="border-b border-red-200 bg-red-50 px-3 py-1 text-xs text-red-700">
					{$openFailure || failure}
				</div>
			{/if}

			<div class="min-h-0 flex-1">
				{#if visible && shown && laidOut === shown.document.id}
					{#key laidOut}
						<SvelteFlow
							bind:nodes
							bind:edges
							{nodeTypes}
							{edgeTypes}
							fitView
							minZoom={0.05}
							nodesDraggable={false}
							nodesConnectable={false}
							nodesFocusable={false}
							edgesFocusable={false}
							deleteKey={null}
							onnodeclick={({ node }) =>
								selection.set(node.type === 'frame' ? (node.data.name as string) : node.id)}
							onpaneclick={() => selection.set(null)}
						>
							<Refit />
							<Background />
							<Controls showLock={false} />
						</SvelteFlow>
					{/key}
				{:else if !shown}
					<div
						class="flex h-full items-center justify-center p-6 text-center text-sm text-slate-500"
					>
						Waiting for a running controller's document. Or open a file, or drop one here.<br />
						Write one with: python -m fcs_apps.compositions.inspection sifly tracking --out sifly-tracking.json
					</div>
				{/if}
			</div>
			{#snippet failed(error, reset)}<PaneFailure {error} {reset} />{/snippet}
		</svelte:boundary>
	{/key}
</div>
