// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@xyflow/svelte', () => import('./testing/xyflow'));
vi.mock('$lib/ros/topics', () => ({ watchTopics: () => () => {} }));

import { ACTIONS } from './actions';
import BlockNode from './BlockNode.svelte';
import { pointed, received, shownDocument } from './documentStore';
import { HEADER, PADDING, ROW, shown, sizeOf, SLOT } from './layout';
import { frozen } from './live';
import { latestStep } from './stepStore';
import { step } from './testing/steps';
import type { Block } from './types';

// SiFly's `mpc`: the governor hands the MPC a reference for each elevator command, of its name
const text = readFileSync('src/lib/inspect/fixtures/sifly-mpc.json', 'utf8');
const CRAFT = 'sifly ROM';

const toggle = vi.fn();
let destroy: (() => void) | null = null;
function render(block: Block, holds = 0) {
	const target = document.body.appendChild(document.createElement('div'));
	const component = mount(BlockNode, {
		target,
		props: { data: { block, holds } },
		context: new Map([[ACTIONS, { toggle }]])
	});
	flushSync();
	destroy = () => {
		unmount(component);
		target.remove();
	};
	return target;
}
const diagram = () => get(shownDocument)!.document.diagram;
const mpc = () => diagram().blocks.find((b) => b.role === 'mpc')!;
/** The label of the port `name` on a side of the block: its name and, for a live flow, its slot. */
const label = (target: HTMLElement, side: 'in' | 'out', name: string) =>
	[...target.querySelectorAll<HTMLElement>(`.port.${side}`)].find((port) =>
		[...port.children].some((child) => child.textContent === name)
	)!;

beforeEach(() => {
	received(text);
	latestStep.set(null);
	frozen.set(null);
	pointed.set({ signal: null, block: null });
});
afterEach(() => {
	destroy?.();
	destroy = null;
});

describe('BlockNode', () => {
	it('draws a row per port, a handle on each, its type in the header', () => {
		const target = render(mpc());
		expect(target.querySelector('header')!.textContent).toMatch(/Regulating MPC\s*Mpc/);
		expect(target.querySelectorAll('.row')).toHaveLength(mpc().inputs.length);
		expect(target.querySelectorAll('[data-type="target"]')).toHaveLength(mpc().inputs.length);
		expect(
			[...target.querySelectorAll('[data-type="source"]')].map((h) => h.getAttribute('data-handle'))
		).toEqual(['out:elevator_P_cmd', 'out:elevator_S_cmd']);
	});

	it('pointed at on a command, marks the command and not the reference of its name', () => {
		const target = render(mpc());
		const command = label(target, 'out', 'elevator_P_cmd');
		const reference = label(target, 'in', 'elevator_P_cmd');
		command.dispatchEvent(new MouseEvent('mouseenter'));
		flushSync();
		expect(get(pointed).signal).toMatchObject({ flow: 'command', carries: 'elevator_P_cmd' });
		expect(command.classList.contains('carried')).toBe(true);
		expect(reference.classList.contains('carried')).toBe(false);
		command.dispatchEvent(new MouseEvent('mouseleave'));
		flushSync();
		expect(get(pointed).signal).toBeNull();
		expect(command.classList.contains('carried')).toBe(false);
	});

	it('shows a live value whole in its slot, however small: fewer digits, never a cut number', () => {
		const target = render(mpc());
		const slot = () => label(target, 'out', 'elevator_P_cmd').querySelector('.slot')!;
		expect(slot().textContent).toBe('');
		const id = get(shownDocument)!.document.id;
		// 5.731e-10° is nine characters at four digits, and reads `5.731e-1` cut to the slot
		const command = { elevator_P_cmd: (5.731e-10 * Math.PI) / 180, elevator_S_cmd: -0.05 };
		latestStep.set({ step: step({ document: id, command }), at: Date.now() });
		flushSync();
		expect(slot().textContent).toBe('5.73e-10');
		expect(slot().textContent!.length).toBeLessThanOrEqual(SLOT);
		expect(label(target, 'out', 'elevator_S_cmd').querySelector('.slot')!.textContent).toBe(
			'-2.865'
		);
	});

	it('says in its header where the command came from when it is not a plan it accepted', () => {
		const target = render(mpc());
		const id = get(shownDocument)!.document.id;
		latestStep.set({
			step: step({ document: id, accepted: false, source: 'last plan', status: 4 }),
			at: Date.now()
		});
		flushSync();
		expect(target.querySelector('header')!.textContent).toContain('last plan');
		expect(target.querySelector('header')!.style.background).toBe('var(--color-red-700)');
	});

	it('that holds others says how many in a row the layout made room for, and opens', () => {
		const craft = shown(diagram(), new Set([CRAFT])).blocks.find((b) => b.name === CRAFT)!;
		const holds = diagram().blocks.filter((b) => b.parent === CRAFT).length;
		for (const block of [craft, { ...craft, role: 'part' as const }]) {
			const target = render(block, holds);
			expect(target.querySelector('.holds')!.textContent).toBe(`${holds} parts`);
			// as many rows as the layout sized the block for
			expect(target.querySelectorAll('.row')).toHaveLength(
				(sizeOf(block, holds).height - HEADER - PADDING) / ROW
			);
			destroy!();
		}
		const target = render(craft, holds);
		target.querySelector('button')!.click();
		expect(toggle).toHaveBeenCalledWith(CRAFT);
	});
});
