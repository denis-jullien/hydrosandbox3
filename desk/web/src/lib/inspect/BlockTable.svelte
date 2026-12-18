<!--
  BlockTable — a block's page as one table (`blockRows`): groups that open and shut, a nested
  record under its type's name. The name, the value as designed or at the operating point, the
  value at the tick on show and the unit are the same four columns at every level. A vector is
  written out and wraps; a value in a range has the range under it and a bar for where it sits; a
  knob turned away from its designed number is marked, and what the tick did not satisfy. A live
  value that is a field of the step is a button: a click plots it.
-->
<script lang="ts">
	import { SvelteSet } from 'svelte/reactivity';
	import { blockRows, shownRows } from './blockRows';
	import { plot, PLOT } from './plotting';
	import RangeBar from './RangeBar.svelte';
	import type { Step } from './stepStore';
	import type { Block, Document, Point } from './types';

	let {
		block,
		document,
		point,
		step,
		tick,
		held
	}: {
		block: Block;
		document: Document;
		point: Point | null;
		/** The tick on show, when the controller is running. */
		step: Step | null;
		/** The tick's time as shown, s. */
		tick: string | null;
		held: boolean;
	} = $props();

	const rows = $derived(blockRows(block, document, point, step, held));
	const live = $derived(rows.some((row) => row.now !== ''));
	/** What was opened or shut by hand, by block: it stays so when the block is come back to. */
	const toggled = new SvelteSet<string>();
	const key = (id: string) => `${block.name}|${id}`;
	const shown = $derived(
		shownRows(rows, new Set(rows.filter((row) => toggled.has(key(row.id))).map((row) => row.id)))
	);
	/** A value that is numbers (a vector, a range, a bound) is set in the numbers' face; words are not. */
	const NUMBERS = /^[-+\d.,e\s[\]∞≤]*$/;
	const toggle = (id: string) =>
		toggled.has(key(id)) ? toggled.delete(key(id)) : toggled.add(key(id));
</script>

<table class="w-full max-w-xl" style="--range-bar: 56px">
	<thead>
		<tr class="text-right text-slate-500">
			<th></th>
			<th class="pl-2 font-normal"
				>{block.role === 'part' || block.role === 'craft' ? (point?.label ?? '') : 'design'}</th
			>
			{#if live}<th class="pl-2 font-normal">{held ? 'held' : 'now'}</th>{/if}
			<th></th>
		</tr>
	</thead>
	<tbody>
		{#each shown as row (row.id)}
			<!-- a group with nothing of its own to say takes the whole row: its name does not widen the names' column -->
			{@const alone = row.holds && !(row.value || row.note || row.now || row.unit)}
			<tr
				class="{row.depth === 0 ? 'border-t border-slate-200' : 'hover:bg-slate-50'} {row.failing
					? 'text-red-700'
					: ''}"
			>
				<td
					class="max-w-32 truncate py-0.5 pr-1 align-top whitespace-nowrap"
					title={row.name}
					style:padding-left="{row.depth * 8}px"
					colspan={alone ? (live ? 4 : 3) : 1}
				>
					{#if row.holds}
						<button
							class="w-full text-left {row.depth === 0
								? 'font-semibold'
								: row.failing
									? ''
									: 'text-slate-600'}"
							aria-expanded={row.open}
							onclick={() => toggle(row.id)}
							><span class="inline-block w-3 text-slate-500">{row.open ? '▾' : '▸'}</span
							>{row.name}</button
						>
					{:else}
						<span class="pl-3 {row.failing ? '' : 'text-slate-600'}">{row.name}</span>
					{/if}
				</td>
				{#if !alone}
					<td
						class="py-0.5 pl-2 text-right align-top wrap-anywhere {NUMBERS.test(row.value)
							? 'font-mono'
							: ''}"
					>
						{row.value}
						{#if row.note || row.within}
							<div class="flex flex-wrap items-center justify-end gap-x-2 font-sans text-slate-500">
								{#if row.note}<span class={row.within ? 'whitespace-nowrap' : ''}>{row.note}</span
									>{/if}
								{#if row.within}
									<RangeBar
										low={row.within.low}
										high={row.within.high}
										value={row.within.value}
										live={row.within.live}
									/>
								{/if}
							</div>
						{/if}
					</td>
					{#if live}
						<td
							class="py-0.5 pl-2 text-right align-top font-mono {row.changed
								? 'font-semibold text-amber-700'
								: ''}"
						>
							{#if row.plot}
								{@const plotted = row.plot}
								<button
									class="decoration-dotted hover:underline"
									title="Plot it ({PLOT})"
									onclick={() => plot(plotted)}>{row.now}</button
								>
							{:else}{row.now}{/if}
						</td>
					{/if}
					<td class="py-0.5 pl-1 align-top whitespace-nowrap text-slate-500">{row.unit}</td>
				{/if}
			</tr>
		{/each}
	</tbody>
</table>
{#if live && tick && block.role !== 'mpc'}
	<p class="mt-1 text-slate-500">{held ? 'held' : 'now'}: the tick at t {tick} s</p>
{/if}
