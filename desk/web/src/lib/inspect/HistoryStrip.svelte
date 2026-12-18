<!--
  HistoryStrip — the last 60 s of ticks as a band, oldest left: green where the controller flew a plan
  it accepted, amber where it flew a fallback, grey where it sent no command, nothing where ticks are
  missing. A fallback of a few ticks is drawn at least 2 px wide, over the others: it is what the
  strip is for. A click holds the view on the tick under the pointer (the dark mark); the summary
  counts what the band shows. Painted when a tick arrives or the view is held, not per frame.
-->
<script lang="ts">
	import { freeze, live } from './live';
	import { history, HISTORY, lasted, nearest, outcome, shownSpan, type Outcome } from './stepStore';

	// the theme's colours, by the names of their CSS variables: a canvas is given their values
	const COLOURS: Record<Outcome, string> = {
		accepted: '--color-emerald-500',
		fallback: '--color-amber-500',
		none: '--color-slate-400'
	};
	const TRACK = '--color-slate-100';
	const MARK = '--color-slate-900';
	const HEIGHT = 14;
	let canvas: HTMLCanvasElement;
	let width = $state(0);

	const steps = $derived($history);
	const [from] = $derived(shownSpan(steps));
	const durations = $derived(lasted(steps));
	const counts = $derived({
		fallback: steps.filter((s) => outcome(s) === 'fallback').length,
		none: steps.filter((s) => outcome(s) === 'none').length
	});
	const held = $derived($live.held ? $live.step : null);

	$effect(() => {
		const context = canvas?.getContext('2d');
		if (!context || !width) return;
		const ratio = globalThis.devicePixelRatio ?? 1;
		canvas.width = Math.round(width * ratio);
		canvas.height = Math.round(HEIGHT * ratio);
		context.setTransform(ratio, 0, 0, ratio, 0, 0);
		const theme = getComputedStyle(canvas);
		const colour = (variable: string) => theme.getPropertyValue(variable).trim();
		context.clearRect(0, 0, width, HEIGHT);
		context.fillStyle = colour(TRACK);
		context.fillRect(0, 0, width, HEIGHT);
		const x = (time: number) => ((time - from) / HISTORY) * width;
		// the rare outcomes last, so a single fallback tick is never painted over
		for (const kind of ['accepted', 'none', 'fallback'] as const) {
			context.fillStyle = colour(COLOURS[kind]);
			steps.forEach((step, i) => {
				if (outcome(step) !== kind) return;
				context.fillRect(
					x(step.time),
					0,
					Math.max(kind === 'accepted' ? 1 : 2, (durations[i] / HISTORY) * width),
					HEIGHT
				);
			});
		}
		if (held) {
			context.fillStyle = colour(MARK);
			context.fillRect(x(held.time) - 1, 0, 2, HEIGHT);
		}
	});

	function pick(event: MouseEvent) {
		const box = canvas.getBoundingClientRect();
		const step = nearest(steps, from + ((event.clientX - box.left) / box.width) * HISTORY);
		if (step) freeze(step);
	}
</script>

<div class="flex items-center gap-3 border-b border-slate-200 bg-white px-3 py-1 text-xs">
	<div class="min-w-0 flex-1" bind:clientWidth={width}>
		<canvas
			bind:this={canvas}
			style:width="100%"
			style:height="{HEIGHT}px"
			class="block cursor-pointer rounded"
			onclick={pick}
			title="The last {HISTORY} s: click a tick to hold the view on it"
		></canvas>
	</div>
	<span class="whitespace-nowrap text-slate-500" class:text-amber-700={counts.fallback > 0}>
		{counts.fallback} fallback{counts.fallback === 1 ? '' : 's'}{counts.none
			? `, ${counts.none} without a command`
			: ''} in {Math.min(HISTORY, Math.round((steps.at(-1)?.time ?? 0) - (steps[0]?.time ?? 0)))} s
	</span>
</div>
