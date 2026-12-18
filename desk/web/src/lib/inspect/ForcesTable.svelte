<!--
  ForcesTable — each part's wrench on the craft, the rigid body's own Coriolis wrench and their
  total, in one table made to be read in a narrow pane: the tick's ("now"), the operating point's,
  or the first less the second, chosen above it; where six columns do not fit, the forces or the
  moments. A bar behind each number is its share of the
  largest of its axis; the parts that add nothing are folded into one row. Pointing at a row marks
  the part in the diagram, a click on its name selects it; at an operating point a part's row opens
  onto its signals.
-->
<script lang="ts">
	import { ToggleGroup } from 'bits-ui';
	import { SvelteSet } from 'svelte/reactivity';
	import { pointed, selection } from './documentStore';
	import {
		bar,
		columns,
		difference,
		floorOf,
		HALVES,
		quiet,
		scales,
		views,
		type Half,
		type View,
		type Wrenches
	} from './forces';
	import { number, quantity } from './format';
	import { AXES } from './types';

	let {
		now,
		design,
		label,
		tick,
		held
	}: {
		/** The tick's wrenches, when the controller reports them. */
		now: Wrenches | null;
		/** The operating point's, when its breakdown was made. */
		design: Wrenches | null;
		/** The operating point's label. */
		label: string;
		/** The tick's time as shown, s. */
		tick: string | null;
		held: boolean;
	} = $props();

	const WIDTH = 6; // characters a number is written in: six columns fit a narrow pane
	const UNITS = ['N', 'N', 'N', 'N·m', 'N·m', 'N·m'];
	const available = $derived(views(now, design));
	let chosen = $state<View | null>(null);
	const view = $derived(chosen && available.includes(chosen) ? chosen : (available[0] ?? null));
	const shown = $derived(
		view === 'now'
			? now
			: view === 'design'
				? design
				: view === 'difference' && now && design
					? difference(now, design)
					: null
	);
	const floor = $derived(shown ? floorOf(shown) : 0);
	const scale = $derived(shown ? scales(shown) : []);
	const silent = $derived(shown ? quiet(shown, floor) : []);
	let folded = $state(true);
	let width = $state(0); // the table's room, px
	let half = $state<Half>('forces');
	const shownAxes = $derived(columns(width, half));
	const rows = $derived(
		shown ? shown.parts.filter((part) => !folded || !silent.includes(part.name)) : []
	);
	/** The parts whose row is open onto its signals. */
	const expanded = new SvelteSet<string>();
	const named = $derived<Record<View, [string, string]>>({
		now: [
			held ? 'held' : 'now',
			"the controller's model at the tick, with the parameters it predicts with"
		],
		design: [label, `the model at ${label}, with its nominal parameters`],
		difference: ['Δ', `${held ? 'the tick held' : 'now'} less ${label}`]
	});
</script>

{#snippet cells(wrench: number[])}
	{#each shownAxes as i (i)}
		{@const value = wrench[i]}
		{@const drawn = bar(value, scale[i], floor)}
		<td class="relative py-0.5 pl-1 text-right font-mono">
			<span
				class="absolute inset-y-px {value < 0 ? 'bg-rose-100' : 'bg-sky-100'}"
				style="left: {drawn.left}%; width: {drawn.width}%"
			></span><span class="relative">{number(value, floor, WIDTH)}</span>
		</td>
	{/each}
{/snippet}

{#if shown && view}
	<div class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
		{#if available.length > 1}
			<ToggleGroup.Root
				type="single"
				value={view}
				onValueChange={(value) => {
					if (value) chosen = value as View;
				}}
				aria-label="Which forces"
				class="inline-flex overflow-hidden rounded border border-slate-300"
			>
				{#each available as option (option)}
					<ToggleGroup.Item
						value={option}
						title={named[option][1]}
						class="px-1.5 py-0.5 text-slate-600 hover:bg-slate-100 data-[state=on]:bg-slate-700 data-[state=on]:text-white"
						>{named[option][0]}</ToggleGroup.Item
					>
				{/each}
			</ToggleGroup.Root>
		{:else}
			<span class="text-slate-500">{named[view][0]}</span>
		{/if}
		{#if shownAxes.length < AXES.length}
			<ToggleGroup.Root
				type="single"
				value={half}
				onValueChange={(value) => {
					if (value) half = value as Half;
				}}
				aria-label="Which half of the wrench"
				class="inline-flex overflow-hidden rounded border border-slate-300"
			>
				{#each HALVES as option (option)}
					<ToggleGroup.Item
						value={option}
						class="px-1.5 py-0.5 text-slate-600 hover:bg-slate-100 data-[state=on]:bg-slate-700 data-[state=on]:text-white"
						>{option}</ToggleGroup.Item
					>
				{/each}
			</ToggleGroup.Root>
		{/if}
		{#if view !== 'design' && tick}<span class="font-mono text-slate-500">t {tick} s</span>{/if}
	</div>
	<div class="overflow-x-auto" bind:clientWidth={width}>
		<table class="mt-1 w-full max-w-xl text-[11px]">
			<thead>
				<tr class="text-right text-slate-500">
					<th class="text-left font-normal">part</th>
					{#each shownAxes as i (i)}
						<th class="pl-1 font-normal"
							>{AXES[i]}
							<div class="text-[10px] text-slate-400">{UNITS[i]}</div></th
						>
					{/each}
				</tr>
			</thead>
			<tbody>
				{#each rows as part (part.name)}
					{@const signals = view === 'design' ? (part.signals ?? []) : []}
					<tr
						class="hover:bg-slate-50"
						onmouseenter={() => pointed.update((p) => ({ ...p, block: part.name }))}
						onmouseleave={() => pointed.update((p) => ({ ...p, block: null }))}
					>
						<td class="max-w-28 truncate py-0.5 pr-1 whitespace-nowrap" title={part.name}
							>{#if signals.length}<button
									class="mr-0.5 text-slate-500"
									aria-expanded={expanded.has(part.name)}
									title="Its signals"
									onclick={() =>
										expanded.has(part.name) ? expanded.delete(part.name) : expanded.add(part.name)}
									>{expanded.has(part.name) ? '▾' : '▸'}</button
								>{/if}<button
								class="text-blue-700 hover:underline"
								onclick={() => selection.set(part.name)}>{part.name}</button
							></td
						>
						{@render cells(part.wrench)}
					</tr>
					{#if signals.length && expanded.has(part.name)}
						<tr>
							<td colspan={shownAxes.length + 1} class="pb-1 pl-4">
								<table>
									<tbody>
										{#each signals as signal (signal.name)}
											<tr>
												<td class="py-0.5 pr-2 text-slate-500">{signal.name}</td>
												<td class="py-0.5 pr-1 font-mono"
													>{signal.values
														.map((v) => quantity(v, signal.unit, 1e-12)[0])
														.join(', ')}</td
												>
												<td class="py-0.5 text-slate-500">{quantity(0, signal.unit)[1]}</td>
											</tr>
										{/each}
									</tbody>
								</table>
							</td>
						</tr>
					{/if}
				{/each}
				{#if silent.length}
					<tr>
						<td colspan={shownAxes.length + 1} class="py-0.5">
							<button
								class="text-slate-500 hover:underline"
								aria-expanded={!folded}
								title={silent.join(', ')}
								onclick={() => (folded = !folded)}
								>{folded ? '▸' : '▾'}
								{silent.length}
								{silent.length === 1 ? 'part adds' : 'parts add'} nothing</button
							>
						</td>
					</tr>
				{/if}
				<tr
					title="-C_RB(nu) nu: the rigid body's own, which the equations of motion apply and no part adds"
				>
					<td class="py-0.5 pr-1 text-slate-600">Coriolis</td>
					{@render cells(shown.coriolis)}
				</tr>
				<tr
					class="border-t border-slate-300 font-semibold"
					title="the net wrench: mass times acceleration, zero in steady flight"
				>
					<td class="py-0.5 pr-1">total</td>
					{@render cells(shown.total)}
				</tr>
			</tbody>
		</table>
	</div>
	<p class="mt-1 text-slate-500">{named[view][1]}; body axes, about the body origin</p>
{/if}
