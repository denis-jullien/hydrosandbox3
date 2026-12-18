// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('$lib/ros/topics', () => ({ watchTopics: () => () => {} }));

import { received, shownDocument } from './documentStore';
import HistoryStrip from './HistoryStrip.svelte';
import { frozen } from './live';
import { history, latestStep } from './stepStore';
import { step } from './testing/steps';

// 600 px for 60 s: 10 px a second
const WIDTH = 600;
/** What the last repaint drew over the track: each rectangle's colour (the theme's variable) and span. */
let painted: { colour: string; from: number; to: number }[] = [];
let repaints = 0;
const context = {
	fillStyle: '',
	setTransform() {},
	clearRect() {
		painted = [];
		repaints++;
	},
	fillRect(x: number, _y: number, width: number) {
		if (width < WIDTH) painted.push({ colour: this.fillStyle, from: x, to: x + width });
	}
};

let destroy: (() => void) | null = null;
function render() {
	const target = document.body.appendChild(document.createElement('div'));
	const component = mount(HistoryStrip, { target });
	flushSync();
	destroy = () => {
		unmount(component);
		target.remove();
	};
	return target;
}
/** A second a tick, for round numbers: the strip then ends at the newest tick's time + 1. */
function ticks(times: number[], over: Record<number, object> = {}) {
	const id = get(shownDocument)!.document.id;
	const steps = times.map((time) => step({ document: id, step: time, time, ...over[time] }));
	history.set(steps);
	latestStep.set({ step: steps.at(-1)!, at: Date.now() });
	flushSync();
	return steps;
}

beforeEach(() => {
	received(readFileSync('src/lib/inspect/fixtures/document-regulating.json', 'utf8'));
	history.set([]);
	latestStep.set(null);
	frozen.set(null);
	repaints = 0;
	vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context as never);
	vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(WIDTH);
	vi.spyOn(window, 'getComputedStyle').mockReturnValue({
		getPropertyValue: (variable: string) => variable
	} as never);
});
afterEach(() => {
	destroy?.();
	destroy = null;
	vi.restoreAllMocks();
});

describe('HistoryStrip', () => {
	it('paints each tick in the colour of what it did, the newest at the right edge', () => {
		const target = render();
		ticks([10, 11, 12, 13], {
			11: { accepted: false, source: 'last plan' },
			12: { noCommand: 'the adapter has no state yet' }
		});
		// the strip ends at 14 s: 13 s is its last 10 px
		expect(painted).toEqual([
			{ colour: '--color-emerald-500', from: 560, to: 570 },
			{ colour: '--color-emerald-500', from: 590, to: 600 },
			{ colour: '--color-slate-400', from: 580, to: 590 },
			{ colour: '--color-amber-500', from: 570, to: 580 }
		]);
		expect(target.textContent).toMatch(/1 fallback, 1 without a command in 3 s/);
	});

	it('leaves unpainted the stretch where ticks are missing', () => {
		render();
		// a fallback at 13 s, then nothing until 20 s
		ticks([10, 11, 12, 13, 20, 21], { 13: { accepted: false, source: 'last plan' } });
		const fallback = painted.find((mark) => mark.colour === '--color-amber-500')!;
		expect(fallback.to - fallback.from).toBe(10); // its own second, not the seven that follow
		const [gapFrom, gapTo] = [fallback.to, painted.find((mark) => mark.to === WIDTH - 10)!.from];
		expect(gapTo - gapFrom).toBe(60);
		expect(painted.filter((mark) => mark.to > gapFrom && mark.from < gapTo)).toEqual([]);
	});

	it('paints when a tick arrives, not otherwise', () => {
		render();
		const steps = ticks([10, 11, 12]);
		const before = repaints;
		flushSync();
		latestStep.set({ step: steps.at(-1)!, at: Date.now() }); // the same tick, seen again
		flushSync();
		expect(repaints).toBe(before);
		ticks([10, 11, 12, 13]);
		expect(repaints).toBe(before + 1);
	});

	it('holds the view on the tick clicked, and marks it', () => {
		const target = render();
		const steps = ticks([10, 11, 12, 13]);
		const canvas = target.querySelector('canvas')!;
		vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue({ left: 0, width: WIDTH } as DOMRect);
		// the strip shows -46 s to 14 s: 572 px is 11.2 s
		canvas.dispatchEvent(new MouseEvent('click', { clientX: 572, bubbles: true }));
		flushSync();
		expect(get(frozen)).toBe(steps[1]);
		expect(painted.at(-1)).toEqual({ colour: '--color-slate-900', from: 569, to: 571 });
	});
});
