<!--
  InspectorPanel — what the selected block of the controller's diagram is made of, from the same
  document. A block's page is one table (BlockTable): for the MPC what `describe` prints (what a
  plan must satisfy, the horizon, the cost rows, the trim, bounds and limits) and what the tick
  did, for the observer its settings and its estimate, for a part its share of the wrench, its
  signals, states and limits, for any block its ports and its own numbers. Above it, for the craft,
  its operating point, each part's share of the wrench (ForcesTable) and the modes. With nothing
  selected, the document and the list of its blocks. Angles are shown in degrees; weights, gains
  and matrix entries as they are. What cannot be drawn says why in place of the sections.
-->
<script lang="ts">
	import { openFailure, selection, shownDocument } from './documentStore';
	import { live, watchDocument, watchSteps } from './live';
	import BlockTable from './BlockTable.svelte';
	import { ofStep } from './forces';
	import ForcesTable from './ForcesTable.svelte';
	import { number, pole, time } from './format';
	import MatrixMap from './MatrixMap.svelte';
	import { modes as modesOf } from './modes';
	import PaneFailure from './PaneFailure.svelte';
	import PoleMap from './PoleMap.svelte';
	import { failed, type Block } from './types';

	let { visible }: { visible: boolean } = $props();
	const document = $derived($shownDocument?.document ?? null);
	const block = $derived<Block | null>(
		document?.diagram.blocks.find((b) => b.name === $selection) ?? null
	);
	const controller = $derived(document?.controller ?? null);
	let chosen = $state(0); // which operating point
	const point = $derived(document?.points[Math.min(chosen, document.points.length - 1)] ?? null);
	const breakdown = $derived(point && !failed(point.breakdown) ? point.breakdown : null);
	const linear = $derived(point && !failed(point.linear) ? point.linear : null);
	// Why an analysis has no result, read here: in the markup `failed` is the boundary's snippet.
	const noBreakdown = $derived(point && failed(point.breakdown) ? point.breakdown.error : null);
	const noLinear = $derived(point && failed(point.linear) ? point.linear.error : null);
	const modes = $derived(linear ? modesOf(linear.poles) : []);
	const unstable = $derived(modes.filter((m) => !m.stable).length);

	$effect(() => watchDocument()); // from the mount on: it is sent once (see `watchDocument`)
	$effect(() => {
		if (visible) return watchSteps();
	});
	const step = $derived($live.step);
	/** Each part's wrench on the controller's model at the tick on show, when it reports them. */
	const forcesNow = $derived(step ? ofStep(step.parts, step.coriolis) : null);
	const matrices = $derived(
		linear
			? ([
					['A', linear.a, linear.states],
					['B', linear.b, linear.inputs]
				] as const)
			: []
	);
</script>

{#snippet row(label: string, value: string, unit = '')}
	<tr
		><td class="py-0.5 pr-3 text-slate-500">{label}</td><td class="py-0.5 pr-2 font-mono"
			>{value}</td
		><td class="py-0.5 text-slate-500">{unit}</td></tr
	>
{/snippet}

<div class="h-full overflow-auto bg-white p-3 text-xs text-slate-900">
	{#if !visible}
		<!-- nothing is drawn for a hidden panel -->
	{:else if !document}
		<p class="text-slate-500">No controller document: open one in the Controller panel.</p>
		{#if $openFailure}<p class="mt-1 text-red-700">{$openFailure}</p>{/if}
	{:else}
		<!-- stays put while the page scrolls: what is on show, the way back, the tick -->
		<header
			class="sticky -top-3 z-10 -mx-3 -mt-3 mb-3 border-b border-slate-200 bg-white px-3 pt-3 pb-2"
		>
			<div class="flex items-baseline justify-between gap-2">
				<div class="truncate text-sm font-semibold">{block ? block.name : document.name}</div>
				{#if step}
					<div class="shrink-0 whitespace-nowrap text-slate-500">
						<span
							class="rounded px-1 {$live.held
								? 'bg-amber-100 text-amber-800'
								: 'bg-emerald-100 text-emerald-800'}">{$live.held ? 'held' : 'live'}</span
						>
						<span class="font-mono">t {time(step.time)} s</span>
					</div>
				{/if}
			</div>
			<div class="text-slate-500">
				{#if block}{block.type} · {block.role}{:else}{document.kind} ·
					<span class="font-mono">{document.id}</span>{/if}
			</div>
			{#if block}<button
					class="mt-1 text-blue-700 hover:underline"
					onclick={() => selection.set(null)}>← {document.name}</button
				>{/if}
			{#if document.points.length > 1}
				<label class="mt-1 block text-slate-500">
					at
					<select
						class="rounded border border-slate-300 px-1 py-0.5 text-slate-900"
						bind:value={chosen}
					>
						{#each document.points as p, i (i)}<option value={i}>{p.label}</option>{/each}
					</select>
				</label>
			{/if}
		</header>

		{#key document.id}
			<svelte:boundary>
				{#if !block}
					{#if document.origin}
						<details open class="mb-3">
							<summary class="cursor-pointer font-semibold">Origin</summary>
							<table class="mt-1">
								<tbody
									>{#each Object.entries(document.origin) as [key, value] (key)}{@render row(
											key,
											String(value)
										)}{/each}</tbody
								>
							</table>
						</details>
					{/if}
					<details open class="mb-3">
						<summary class="cursor-pointer font-semibold">Model</summary>
						<table class="mt-1">
							<tbody>
								{@render row(
									'states',
									String(document.model.states.reduce((n, s) => n + s.size, 0))
								)}
								{@render row('controls', document.model.controls.map((c) => c.name).join(', '))}
								{@render row(
									'water',
									`${number(document.model.environment.rho)} kg/m³, ${document.model.environment.wave}`
								)}
								{@render row('gravity', number(document.model.environment.g), 'm/s²')}
							</tbody>
						</table>
					</details>
					<details open class="mb-3">
						<summary class="cursor-pointer font-semibold">Blocks</summary>
						<ul class="mt-1">
							{#each document.diagram.blocks as b (b.name)}
								<li style:padding-left="{b.parent ? 12 : 0}px">
									<button
										class="py-0.5 text-blue-700 hover:underline"
										onclick={() => selection.set(b.name)}>{b.name}</button
									>
									<span class="text-slate-400">{b.type}</span>
								</li>
							{/each}
						</ul>
					</details>
				{:else}
					<div class="mb-3">
						<BlockTable
							{block}
							{document}
							{point}
							{step}
							tick={step ? time(step.time) : null}
							held={$live.held}
						/>
						{#if block.role === 'host'}
							<p class="mt-1 text-slate-500">
								wrapped around the MPC by the application; its ports say what it takes and gives
							</p>
						{/if}
						{#if block.role === 'mpc' && point}
							<p class="mt-1 text-slate-500">
								a bar: where the value at {point.label} sits in its range{step
									? '; the round mark: now'
									: ''}{step && !step.accepted && controller?.trim
									? ' (the trim: from the last verified plan)'
									: ''}
							</p>
						{/if}
					</div>
					{#if block.role === 'craft' && point}
						<details open class="mb-3">
							<summary class="cursor-pointer font-semibold">Forces</summary>
							<ForcesTable
								now={forcesNow}
								design={breakdown}
								label={point.label}
								tick={step ? time(step.time) : null}
								held={$live.held}
							/>
							{#if noBreakdown}
								<p class="mt-1 text-red-700">{noBreakdown}</p>
							{/if}
						</details>
						<details open class="mb-3">
							<summary class="cursor-pointer font-semibold">Modes at {point.label}</summary>
							{#if linear}
								<p
									class="mt-1"
									class:text-red-700={unstable > 0}
									class:text-slate-500={unstable === 0}
								>
									{linear.states.length} states, {linear.inputs.length} inputs, open loop; {unstable
										? `${unstable} of ${modes.length} modes not stable`
										: `all ${modes.length} modes stable`}
								</p>
								<PoleMap {modes} />
								<table class="mt-1">
									<thead>
										<tr class="text-right text-slate-500">
											<th class="pr-3 text-left font-normal">pole, 1/s</th>
											<th class="pr-3 font-normal">frequency, Hz</th>
											<th class="pr-3 font-normal">damping</th>
											<th class="font-normal">time constant, s</th>
										</tr>
									</thead>
									<tbody>
										{#each modes as m, i (i)}
											<tr class:text-red-700={!m.stable}>
												<td class="py-0.5 pr-3 font-mono">{pole(m.re, m.im)}</td>
												<td class="py-0.5 pr-3 text-right font-mono"
													>{m.im > 0 ? number(m.frequency) : ''}</td
												>
												<td class="py-0.5 pr-3 text-right font-mono"
													>{m.im > 0 && m.damping !== null ? number(m.damping) : ''}</td
												>
												<td class="py-0.5 text-right font-mono"
													>{m.time === null
														? ''
														: `${number(m.time)}${m.re > 0 ? ' (grows)' : ''}`}</td
												>
											</tr>
										{/each}
									</tbody>
								</table>
								{#each matrices as [label, matrix, columns] (label)}
									<details open class="mt-2">
										<summary class="cursor-pointer text-slate-600"
											>{label}, {matrix.length} × {columns.length} (SI)</summary
										>
										<MatrixMap
											{matrix}
											rows={linear.states.map((state) => state.name)}
											columns={columns.map((column) => column.name)}
										/>
									</details>
								{/each}
							{:else if noLinear}
								<p class="mt-1 text-red-700">{noLinear}</p>
							{/if}
						</details>
					{/if}
				{/if}
				{#snippet failed(error, reset)}<PaneFailure {error} {reset} />{/snippet}
			</svelte:boundary>
		{/key}
	{/if}
</div>
