<script lang="ts">
	// The poles on the complex plane: the real part across, the imaginary part up, both on a signed
	// logarithmic scale (linear within ±1 1/s) so a slow unstable mode and a fast stable one are both
	// readable. The unstable half is tinted and its poles red; each pole names itself on hover.
	import { pole as poleText } from './format';
	import { symlog, ticks, type Mode } from './modes';

	let { modes }: { modes: Mode[] } = $props();

	const W = 320;
	const H = 190;
	const M = { left: 34, right: 10, top: 8, bottom: 22 };
	const left = $derived(Math.max(1, ...modes.map((m) => -m.re)));
	const right = $derived(Math.max(1, ...modes.map((m) => m.re)));
	const up = $derived(Math.max(1, ...modes.map((m) => m.im)));
	const x = (re: number) =>
		M.left +
		((symlog(re) + symlog(left)) / (symlog(left) + symlog(right))) * (W - M.left - M.right);
	const y = (im: number) =>
		M.top + ((symlog(up) - symlog(im)) / (2 * symlog(up))) * (H - M.top - M.bottom);
	const xTicks = $derived(
		ticks(Math.max(left, right)).filter((t) => t >= -left * 1.0001 && t <= right * 1.0001)
	);
	const yTicks = $derived(ticks(up));
	const marks = $derived(modes.flatMap((m) => (m.im > 0 ? [m, { ...m, im: -m.im }] : [m])));
</script>

<svg
	viewBox="0 0 {W} {H}"
	class="w-full max-w-md"
	role="img"
	aria-label="Pole map: {modes.filter((m) => !m.stable).length} of {modes.length} modes not stable"
>
	<rect
		x={x(0)}
		y={M.top}
		width={W - M.right - x(0)}
		height={H - M.top - M.bottom}
		class="fill-red-100"
	/>
	{#each xTicks as t (t)}
		<line
			x1={x(t)}
			x2={x(t)}
			y1={M.top}
			y2={H - M.bottom}
			class={t === 0 ? 'stroke-slate-600' : 'stroke-slate-200'}
		/>
		<text x={x(t)} y={H - 8} text-anchor="middle" font-size="9" class="fill-slate-500">{t}</text>
	{/each}
	{#each yTicks as t (t)}
		<line
			x1={M.left}
			x2={W - M.right}
			y1={y(t)}
			y2={y(t)}
			class={t === 0 ? 'stroke-slate-400' : 'stroke-slate-200'}
		/>
		<text x={M.left - 4} y={y(t) + 3} text-anchor="end" font-size="9" class="fill-slate-500"
			>{t}</text
		>
	{/each}
	{#each marks as m, i (i)}
		<g class={m.stable ? 'stroke-slate-700' : 'stroke-red-700'} stroke-width="1.6">
			<title>{poleText(m.re, m.im)} 1/s</title>
			<line x1={x(m.re) - 4} y1={y(m.im) - 4} x2={x(m.re) + 4} y2={y(m.im) + 4} />
			<line x1={x(m.re) - 4} y1={y(m.im) + 4} x2={x(m.re) + 4} y2={y(m.im) - 4} />
		</g>
	{/each}
	<text x={W - M.right} y={M.top + 9} text-anchor="end" font-size="9" class="fill-red-700"
		>grows</text
	>
	<text x={M.left + 3} y={M.top + 9} font-size="9" class="fill-slate-500">decays · 1/s</text>
</svg>
