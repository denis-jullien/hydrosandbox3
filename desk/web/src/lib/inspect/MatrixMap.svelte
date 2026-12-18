<!--
  MatrixMap — a matrix of a linearisation as a map, to see at a glance what drives what: a cell per
  entry, blue when positive and red when negative, shaded by its size on a logarithmic scale, with
  the entry written in it as briefly as it can be; the entry under the pointer is written out above
  the map, and the numbers in full are a click away. A map wider than its pane scrolls under its
  rows' names.
-->
<script lang="ts">
	import { number } from './format';
	import { brief, largest, shade } from './matrix';

	let {
		matrix,
		rows,
		columns
	}: {
		matrix: number[][];
		/** What each row is the rate of. */
		rows: string[];
		/** What each column is a state or an input of. */
		columns: string[];
	} = $props();

	const most = $derived(largest(matrix));
	let numbers = $state(false);
	let pointed = $state<[number, number] | null>(null);
</script>

<div class="mt-1 flex items-center gap-2 text-slate-500">
	<button
		class="rounded border border-slate-300 px-1.5 hover:bg-slate-100"
		onclick={() => (numbers = !numbers)}>{numbers ? 'map' : 'numbers'}</button
	>
	{#if pointed && !numbers}
		{@const [i, j] = pointed}
		<span class="truncate"
			>d {rows[i]} / d {columns[j]} =
			<span class="font-mono text-slate-900">{number(matrix[i][j], 1e-12 * most)}</span></span
		>
	{:else if !numbers}
		<span>largest {number(most)}; a shade a decade</span>
	{/if}
</div>
<div class="overflow-x-auto">
	{#if numbers}
		<table class="mt-1 font-mono">
			<thead>
				<tr class="text-right text-slate-500">
					<th></th>
					{#each columns as column (column)}<th class="pl-2 font-normal">{column}</th>{/each}
				</tr>
			</thead>
			<tbody>
				{#each matrix as values, i (i)}
					<tr>
						<td class="pr-2 text-slate-500">{rows[i]}</td>
						{#each values as value, j (j)}<td class="pl-2 text-right">{number(value, 1e-12)}</td
							>{/each}
					</tr>
				{/each}
			</tbody>
		</table>
	{:else}
		<table class="mt-1 border-separate border-spacing-px" onmouseleave={() => (pointed = null)}>
			<thead>
				<tr>
					<th></th>
					{#each columns as column, j (column)}
						<th class="h-16 min-w-6 p-0 align-bottom font-normal">
							<span
								class="inline-block whitespace-nowrap [writing-mode:vertical-rl] rotate-180 {pointed?.[1] ===
								j
									? 'text-slate-900'
									: 'text-slate-500'}">{column}</span
							>
						</th>
					{/each}
				</tr>
			</thead>
			<tbody>
				{#each matrix as values, i (i)}
					<tr>
						<td
							class="sticky left-0 z-10 bg-white pr-1 text-right whitespace-nowrap {pointed?.[0] ===
							i
								? 'text-slate-900'
								: 'text-slate-500'}">{rows[i]}</td
						>
						{#each values as value, j (j)}
							{@const strength = shade(value, most)}
							<td
								class="relative h-4 min-w-6 bg-slate-50 p-0 text-center font-mono text-[9px] leading-4"
								title="{rows[i]} / {columns[j]}: {number(value, 1e-12 * most)}"
								onmouseenter={() => (pointed = [i, j])}
							>
								<div
									class="absolute inset-0 {value < 0 ? 'bg-rose-600' : 'bg-sky-600'}"
									style:opacity={strength}
								></div>
								<span class="relative px-px {strength > 0.55 ? 'text-white' : 'text-slate-900'}"
									>{brief(value, 1e-12 * most)}</span
								>
							</td>
						{/each}
					</tr>
				{/each}
			</tbody>
		</table>
	{/if}
</div>
