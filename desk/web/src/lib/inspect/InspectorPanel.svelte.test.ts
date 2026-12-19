// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('$lib/ros/topics', () => ({ watchTopics: () => () => {} }));

import {
	openFailure,
	pointed,
	received,
	runningDocument,
	selection,
	shownDocument
} from './documentStore';
import { graphConfig } from '$lib/stores/graph-config';
import InspectorPanel from './InspectorPanel.svelte';
import { frozen } from './live';
import { latestStep } from './stepStore';
import { step } from './testing/steps';

const text = (name: string) => readFileSync(`src/lib/inspect/fixtures/${name}.json`, 'utf8');
const CRAFT = 'sifly ROM';

let destroy: (() => void) | null = null;
function render() {
	const target = document.body.appendChild(document.createElement('div'));
	const component = mount(InspectorPanel, { target, props: { visible: true } });
	flushSync();
	destroy = () => {
		unmount(component);
		target.remove();
	};
	return target;
}
/** The pane on SiFly's tracking controller, a block selected. */
function on(block: string | null) {
	received(text('sifly-tracking'));
	selection.set(block);
	return render();
}
/** A tick of the document on show arrives. */
function tick(over: object = {}) {
	const latest = step({ document: get(shownDocument)!.document.id, ...over });
	latestStep.set({ step: latest, at: Date.now() });
	flushSync();
}
const section = (target: HTMLElement, title: RegExp) =>
	[...target.querySelectorAll('details')].find((d) =>
		title.test(d.querySelector('summary')!.textContent!)
	)!;
const rowOf = (within: Element, first: string) =>
	[...within.querySelectorAll('tr')].find((tr) => tr.cells[0]?.textContent!.trim() === first)!;
const cells = (row: HTMLTableRowElement) =>
	[...row.cells].map((cell) => cell.textContent!.replace(/\s+/g, ' ').trim());
/** A block's table: its rows as cells, and its groups' names. */
const tableRows = (target: HTMLElement) =>
	[...target.querySelectorAll<HTMLTableRowElement>('tbody tr')].map(cells);
const groups = (target: HTMLElement) =>
	[...target.querySelectorAll('tbody tr.border-t button')].map((b) =>
		b.textContent!.trim().slice(1)
	);
/** The views a Forces table offers, and a click on one. */
const choices = (forces: Element) =>
	[...forces.querySelectorAll('[role="group"] button')].map((b) => b.textContent!.trim());
function choose(forces: Element, view: string) {
	[...forces.querySelectorAll<HTMLElement>('[role="group"] button')]
		.find((b) => b.textContent!.trim() === view)!
		.click();
	flushSync();
}

beforeEach(() => {
	shownDocument.set(null);
	runningDocument.set(null);
	openFailure.set('');
	selection.set(null);
	latestStep.set(null);
	frozen.set(null);
	pointed.set({ signal: null, block: null });
});
afterEach(() => {
	destroy?.();
	destroy = null;
	vi.restoreAllMocks();
});

describe('InspectorPanel', () => {
	it('with no document says so, and why the running one is refused', () => {
		const target = render();
		expect(target.textContent).toContain('No controller document');
		received(JSON.stringify({ ...JSON.parse(text('document-craft')), version: 3 }));
		flushSync();
		expect(target.textContent).toContain(
			"the running controller's document: this viewer reads version 9 documents, got version 3"
		);
	});

	it('with nothing selected lists the blocks; a click selects one, and its page has its ports', () => {
		const target = on(null);
		expect(section(target, /^Blocks/).querySelectorAll('li')).toHaveLength(
			get(shownDocument)!.document.diagram.blocks.length
		);
		[...target.querySelectorAll('button')].find((b) => b.textContent === 'turn slew')!.click();
		flushSync();
		expect(get(selection)).toBe('turn slew');
		// its page is one table: its ports and its own numbers, in groups
		expect(groups(target)).toEqual(['ports', 'TrackingStrategy']);
		expect(tableRows(target)).toContainEqual(['turn_rate', 'in · setpoint', '°/s']);
		expect(tableRows(target)).toContainEqual(['turn_rate', 'out · reference', '°/s']);
		expect(tableRows(target)).toContainEqual(['turn.slew', '57.3', '°/s²']);
		// a knob turned away from its declared number is beside it, marked
		tick({ tuning: { 'turn.slew': 0.5 } });
		expect(tableRows(target)).toContainEqual(['turn.slew', '57.3', '28.65', '°/s²']);
		expect(rowOf(target, 'turn.slew').cells[2].className).toContain('text-amber-700');
		expect(target.textContent).toContain('now: the tick at t 12.500 s');
	});

	it('for the MPC, has one table: what a plan must satisfy, the horizon, the cost by role, the trim, bounds and limits', () => {
		const target = on('Tracking MPC');
		const controller = get(shownDocument)!.document.controller!;
		expect(groups(target)).toEqual([
			'a plan is flown when',
			'horizon',
			`cost (${controller.cost.length})`,
			`trim (${controller.trim!.unknowns.length} unknowns)`,
			'bounds',
			'limits',
			'ports'
		]);
		expect(cells(target.querySelector('thead tr')!)).toEqual(['', 'design', '']);
		// the cost rows under what each is: open, to be read at once
		const roles = tableRows(target)
			.map((row) => row[0])
			.filter((name) => name.startsWith('▾') && !groups(target).includes(name.slice(1)));
		expect(roles).toEqual([
			'▾error from the trim',
			'▾control from its trim',
			'▾rate',
			'▾to its setpoint'
		]);
		// a check, at most what, and of what
		expect(tableRows(target)).toContainEqual(['residual', '≤ 0.02 largest |steady row|', '']);
		// a value in its range: the range and how it is held under it, a bar for where it sits
		const bound = [...target.querySelectorAll<HTMLTableRowElement>('tbody tr')].find(
			(tr) => cells(tr)[0] === 'elevator_P_cmd' && cells(tr)[1].endsWith('· hard')
		)!;
		expect(cells(bound)[1]).toMatch(/^-?[\d.]+ -?[\d.]+ \.\. [\d.]+ · hard$/);
		expect(bound.querySelector('.track')).not.toBeNull();
	});

	it("for the MPC, says the tick's time to the millisecond, what it did and each check beside its limit", () => {
		const target = on('Tracking MPC');
		tick({ time: 4812.35, checks: { residual: 0.004, terminal: 1e-7, cost: 12 } });
		expect(groups(target)[0]).toBe('this tick');
		expect(tableRows(target)).toContainEqual(['▾this tick', '', 't 4812.350', 's']);
		expect(tableRows(target)).toContainEqual(['command from', '', 'plan', '']);
		expect(tableRows(target)).toContainEqual(['solve time', '', '4', 'ms']);
		expect(tableRows(target)).toContainEqual([
			'residual',
			'≤ 0.02 largest |steady row|',
			'0.004',
			''
		]);
		expect(tableRows(target)).toContainEqual(['cost', '', '12', '']); // a check with no limit
		expect(rowOf(target, 'residual').className).not.toContain('text-red-700');
		expect(target.textContent).not.toContain('the tick at t'); // said once, in its own row
	});

	it('for the MPC, marks what the tick did not satisfy: the check over its limit, the plan not accepted', () => {
		const target = on('Tracking MPC');
		tick({ accepted: false, source: 'last plan', checks: { residual: 0.05, terminal: 1e-7 } });
		expect(rowOf(target, 'residual').className).toContain('text-red-700');
		expect(rowOf(target, 'terminal').className).not.toContain('text-red-700');
		expect(cells(rowOf(target, 'accepted'))).toEqual(['accepted', '', 'no (status 0)', '']);
		expect(rowOf(target, 'accepted').className).toContain('text-red-700');
		expect(tableRows(target)).toContainEqual(['command from', '', 'last plan', '']);
	});

	it('for the MPC, has each live weight beside its designed one, marked when it was turned', () => {
		const target = on('Tracking MPC');
		const [first, second] = get(shownDocument)!.document.controller!.cost;
		tick({
			tuning: { [`weight.${first.key}`]: first.weight, [`weight.${second.key}`]: second.weight / 2 }
		});
		expect(rowOf(target, first.name).cells[2].className).not.toContain('text-amber-700');
		expect(rowOf(target, second.name).cells[2].className).toContain('text-amber-700');
	});

	it('for the observer, has its settings, its limits and what it estimates within them', () => {
		const target = on('observer');
		const observer = get(shownDocument)!.document.controller!.observer!;
		expect(groups(target)).toEqual(['observer', 'limits', 'ports']);
		expect(tableRows(target)).toContainEqual(['estimates', observer.parameter, '']);
		const disturbance = [3, 0, 0, 0, 0, 0];
		tick({ disturbance, observer: 'the interval was 0.09 s' });
		expect(groups(target)).toEqual(['observer', 'limits', 'estimate', 'ports']);
		const estimate = [...target.querySelectorAll('tr')].filter(
			(tr) => tr.cells[0]?.textContent!.trim() === 'surge'
		)[1];
		expect(cells(estimate)[2]).toBe('3');
		expect(estimate.querySelector('.track')).not.toBeNull();
		expect(target.textContent).toContain('the interval was 0.09 s');
	});

	it("for the craft, opens a part's row of the Forces table onto its signals, a vector's values written out", () => {
		const target = on(CRAFT);
		const forces = section(target, /^Forces$/);
		// no tick: the operating point's, and nothing to choose between
		expect(forces.querySelector('[role="group"]')).toBeNull();
		expect(forces.textContent).toContain('design trim');
		expect(forces.textContent).not.toContain('alpha_strips');
		// a part of no signal has nothing to open
		expect(rowOf(forces, 'body').querySelector('[title="Its signals"]')).toBeNull();
		const toggle = rowOf(forces, '▸Main').querySelector<HTMLElement>('[aria-expanded="false"]')!;
		toggle.click();
		flushSync();
		expect(toggle.getAttribute('aria-expanded')).toBe('true');
		const main = get(shownDocument)!.document.points[0].breakdown as {
			parts: { name: string; signals: { name: string; values: number[] }[] }[];
		};
		const strips = main.parts.find((p) => p.name === 'Main')!.signals[1];
		expect(strips.name).toBe('alpha_strips');
		expect(strips.values).toHaveLength(4);
		expect(cells(rowOf(forces, 'alpha'))).toEqual(['alpha', '3.337', '°']);
		expect(cells(rowOf(forces, 'circulation'))).toEqual(['circulation', '0.09177', 'm²/s']);
		expect(cells(rowOf(forces, 'alpha_strips'))).toEqual([
			'alpha_strips',
			'3.337, 3.337, 0, 0',
			'°'
		]);
		// the other parts stay shut
		expect(forces.querySelectorAll('[title="Its signals"][aria-expanded="true"]')).toHaveLength(1);
		toggle.click();
		flushSync();
		expect(forces.textContent).not.toContain('alpha_strips');
	});

	it('for the craft, has one Forces table: the tick on show first, the design a click away', () => {
		const target = on(CRAFT);
		tick({
			parts: { body: [-8, 0, 363, 0, -4.1, 0], Main: [-16.5, 0, -456, 0, -91, 0] },
			coriolis: [0, -40, 0, 0, 0, 2]
		});
		const forces = section(target, /^Forces$/);
		const titled = [...target.querySelectorAll('summary')].map((s) => s.textContent!.trim());
		expect(titled.filter((title) => title.startsWith('Forces'))).toEqual(['Forces']); // one table
		expect(choices(forces)).toEqual(['now', 'design trim']); // other parts than the design's: no Δ
		expect(forces.textContent).toContain('t 12.500 s');
		expect(cells(forces.querySelector('thead tr')!)).toEqual([
			'part',
			...['surge N', 'sway N', 'heave N', 'roll N·m', 'pitch N·m', 'yaw N·m']
		]);
		expect(cells(rowOf(forces, 'Main'))).toEqual(['Main', '-16.5', '0', '-456', '0', '-91', '0']);
		expect(cells(rowOf(forces, 'total'))).toEqual([
			'total',
			...['-24.5', '-40', '-93', '0', '-95.1', '2']
		]);
		expect(forces.querySelector('[title="Its signals"]')).toBeNull(); // a step has no signals
		// a bar behind each number: half the cell for the largest of its axis, to the left when negative
		const bars = [...rowOf(forces, 'Main').querySelectorAll<HTMLElement>('td > span.absolute')];
		expect(bars[2].getAttribute('style')).toBe('left: 0%; width: 50%;');
		expect(bars[1].getAttribute('style')).toBe('left: 50%; width: 0%;');
		forces.querySelector('tbody tr')!.dispatchEvent(new MouseEvent('mouseenter'));
		expect(get(pointed).block).toBe('body');

		choose(forces, 'design trim');
		expect(rowOf(forces, '▸ElevC')).toBeDefined();
		expect(forces.textContent).not.toContain('t 12.500 s');
	});

	it('for the craft, folds the parts that add nothing, and shows the tick less the design', () => {
		const target = on(CRAFT);
		const design = get(shownDocument)!.document.points[0].breakdown as {
			parts: { name: string; wrench: number[] }[];
			coriolis: number[];
		};
		// the design's wrenches, 5 N more surge on the body
		const parts = Object.fromEntries(design.parts.map((part) => [part.name, [...part.wrench]]));
		parts.body[0] += 5;
		tick({ parts, coriolis: design.coriolis });
		const forces = section(target, /^Forces$/);
		expect(choices(forces)).toEqual(['now', 'design trim', 'Δ']);
		const still = design.parts.filter((part) => part.wrench.every((value) => value === 0));
		expect(still.length).toBeGreaterThan(1);
		const fold = [...forces.querySelectorAll('button')].find((b) =>
			b.textContent!.includes('add nothing')
		)!;
		expect(fold.textContent!.replace(/\s+/g, ' ').trim()).toBe(
			`▸ ${still.length} parts add nothing`
		);
		expect(rowOf(forces, still[0].name)).toBeUndefined();
		fold.click();
		flushSync();
		expect(cells(rowOf(forces, still[0].name)).slice(1)).toEqual(['0', '0', '0', '0', '0', '0']);

		choose(forces, 'Δ');
		expect(cells(rowOf(forces, 'body'))).toEqual(['body', '5', '0', '0', '0', '0', '0']);
		expect(cells(rowOf(forces, 'total'))).toEqual(['total', '5', '0', '0', '0', '0', '0']);
		expect(forces.textContent).toContain('now less design trim');
	});

	it('for the craft, says why an analysis has no result at the point, the rest still drawn', () => {
		const target = on(null);
		const refused = JSON.parse(text('sifly-tracking'));
		refused.points[0].breakdown = { error: 'not finite at this state', kind: 'not finite' };
		refused.points[0].linear = { error: 'the Jacobian is singular here', kind: 'ValueError' };
		shownDocument.set({ document: refused, source: { kind: 'topic' } });
		selection.set(CRAFT);
		flushSync();
		expect(target.textContent).not.toContain('could not be drawn');
		expect(section(target, /^Forces$/).textContent).toContain('not finite at this state');
		expect(section(target, /^Modes at/).textContent).toContain('the Jacobian is singular here');
		expect(tableRows(target)).toContainEqual(['surge', '5.999', 'm/s']);
	});

	it('for the craft, has how it flies at the operating point and now, its controls and its states', () => {
		const target = on(CRAFT);
		expect(groups(target).slice(0, 4)).toEqual([
			'operating point',
			'solved trim',
			'controls',
			"the parts' states"
		]);
		// the design trim as it was solved: what it solved for, and what it left
		expect(tableRows(target)).toContainEqual(['shaft_cmd', '36.17', 'rev/s']);
		expect(cells(rowOf(target, 'residual'))[1]).toMatch(/^[\d.e-]+ largest row left$/);
		expect(cells(target.querySelector('thead tr')!)).toEqual(['', 'design trim', '']);
		expect(tableRows(target)).toContainEqual(['height', '0.2', 'm']);
		// a tick: level at 6.5 m/s and 0.25 m, the port elevator at 1 degree
		const model = get(shownDocument)!.document.model;
		const x = model.states.flatMap((state) =>
			state.name === 'position'
				? [0, 0, -0.25]
				: state.name === 'q'
					? [1, 0, 0, 0]
					: state.name === 'nu'
						? [6.5, 0, 0, 0, 0, 0]
						: Array.from({ length: state.size }, () => 0)
		);
		const u = model.controls.map((control) => (control.name === 'elevator_P_cmd' ? 0.0174533 : 0));
		tick({ x, u });
		expect(cells(target.querySelector('thead tr')!)).toEqual(['', 'design trim', 'now', '']);
		expect(tableRows(target)).toContainEqual(['surge', '5.999', '6.5', 'm/s']);
		expect(tableRows(target)).toContainEqual(['height', '0.2', '0.25', 'm']);
		expect(tableRows(target)).toContainEqual(['pitch', '1.128', '0', '°']);
		expect(tableRows(target)).toContainEqual(['elevator_P_cmd', '-2.908', '1', '°']);
	});

	it('for the craft, draws A and B as maps: a cell per entry, its value under the pointer, the numbers a click away', () => {
		const target = on(CRAFT);
		const a = section(target, /^A, /);
		const linear = get(shownDocument)!.document.points[0].linear as {
			a: number[][];
			states: { name: string }[];
		};
		const cellsOf = () => [...a.querySelectorAll<HTMLElement>('tbody td > div')];
		expect(cellsOf()).toHaveLength(linear.a.length * linear.a[0].length);
		// a zero is left blank, the largest entry is drawn in full
		const flat = linear.a.flat();
		const most = Math.max(...flat.map(Math.abs));
		expect(cellsOf()[flat.findIndex((v) => v === 0)].style.opacity).toBe('0');
		expect(cellsOf()[flat.findIndex((v) => Math.abs(v) === most)].style.opacity).toBe('1');
		const at = flat.findIndex((v) => v < 0);
		expect(cellsOf()[at].className).toContain('bg-rose-600');
		cellsOf()[at].parentElement!.dispatchEvent(new MouseEvent('mouseenter'));
		flushSync();
		const [i, j] = [Math.floor(at / linear.a[0].length), at % linear.a[0].length];
		expect(a.textContent!.replace(/\s+/g, ' ')).toContain(
			`d ${linear.states[i].name} / d ${linear.states[j].name} =`
		);
		[...a.querySelectorAll('button')].find((b) => b.textContent === 'numbers')!.click();
		flushSync();
		expect(a.querySelectorAll('tbody tr')).toHaveLength(linear.a.length);
		expect(cellsOf()).toHaveLength(0);
	});

	it('plots a live value at a click: its field of the step, in the plot titled Controller', () => {
		const target = on('Main');
		tick({ parts: { Main: [-16.5, 0, -456, 0, -91, 0] } });
		const heave = rowOf(target, 'heave');
		expect(heave.cells[1].querySelector('button')).toBeNull(); // the design's is not a field
		heave.cells[2].querySelector('button')!.click();
		const made = get(graphConfig).plots.find((found) => found.title === 'Controller')!;
		expect(made.series).toEqual([
			{ key: 'fcs_controller_step_part_heave_Main', label: 'Main heave', units: 'N' }
		]);
		graphConfig.reset();
	});

	it('has a header that stays put: what is on show, the way back, and the tick', () => {
		const target = on('Main');
		const header = target.querySelector('header')!;
		expect(header.className).toContain('sticky');
		expect(header.textContent).toContain('Main');
		expect(header.textContent).not.toContain('live');
		tick({ time: 4812.35 });
		expect(header.textContent!.replace(/\s+/g, ' ')).toContain('live t 4812.350 s');
		frozen.set({ epoch: 7, document: get(shownDocument)!.document.id, time: 4812.35 } as never);
		flushSync();
		[...header.querySelectorAll('button')].find((b) => b.textContent!.startsWith('←'))!.click();
		flushSync();
		expect(get(selection)).toBeNull();
	});

	it("for a part, has one table of its wrench, signals, ports and own numbers, a vector's values written out", () => {
		const target = on('Main');
		expect(groups(target)).toEqual(['wrench', 'signals', 'ports', 'LiftingSurface']);
		expect(cells(target.querySelector('thead tr')!)).toEqual(['', 'design trim', '']);
		expect(tableRows(target)).toContainEqual(['heave', '-438.4', 'N']);
		expect(tableRows(target)).toContainEqual(['alpha_strips', '3.337, 3.337, 0, 0', '°']);
		// a nested record is shut until asked: its type's name stands for it
		expect(tableRows(target)).toContainEqual(['▸mount', 'Mount', '']);
		expect(rowOf(target, 'position')).toBeUndefined();
		rowOf(target, '▸mount').querySelector('button')!.click();
		flushSync();
		expect(tableRows(target)).toContainEqual(['position', '-0.1712, 0, 0.7877', 'm']);
		// and a group shuts
		rowOf(target, '▾signals').querySelector('button')!.click();
		flushSync();
		expect(tableRows(target).some((row) => row[1]?.startsWith('3.337, 3.337'))).toBe(false);
		expect(rowOf(target, 'position')).toBeDefined();
	});

	it('for a part, has the tick beside the operating point: its wrench and its states', () => {
		const target = on('elevator_P');
		const states = get(shownDocument)!.document.model.states;
		const x = states.flatMap((state) =>
			Array.from({ length: state.size }, () => (state.name === 'elevator_P.angle' ? 0.02 : 0))
		);
		tick({ x, parts: { elevator_P: [0, 0, 1.5, 0, 0, 0] } });
		expect(cells(target.querySelector('thead tr')!)).toEqual(['', 'design trim', 'now', '']);
		expect(tableRows(target)).toContainEqual(['heave', '0', '1.5', 'N']);
		const angle = tableRows(target).find((row) => row[0] === 'angle' && row[2] !== '')!;
		expect(angle[2]).toBe('1.146');
		// a limit has its range, a bar for where the value sits in it, and the value now
		// (its signal, its state, then its limit, are each named angle)
		const limit = [...target.querySelectorAll('tr')].filter(
			(tr) => tr.cells[0]?.textContent!.trim() === 'angle'
		)[2];
		expect(cells(limit).slice(0, 1)).toEqual(['angle']);
		expect(limit.cells[1].textContent).toContain('..');
		expect(limit.querySelector('.track')).not.toBeNull();
	});

	it('says why in place of the sections when they cannot be drawn, the way back still there', () => {
		vi.spyOn(console, 'error').mockImplementation(() => {});
		const target = on(null);
		// what the parser refuses: a breakdown with no parts
		const broken = JSON.parse(text('sifly-tracking'));
		broken.points[0].breakdown.parts = null;
		shownDocument.set({ document: broken, source: { kind: 'topic' } });
		selection.set(CRAFT);
		flushSync();
		expect(target.querySelector('[role="alert"]')!.textContent).toMatch(
			/This could not be drawn: .+/
		);
		expect(target.querySelector('header')!.textContent).toContain(CRAFT);
		[...target.querySelectorAll('button')].find((b) => b.textContent!.startsWith('←'))!.click();
		target.querySelector<HTMLElement>('[role="alert"] button')!.click();
		flushSync();
		expect(target.querySelector('[role="alert"]')).toBeNull();
		expect(section(target, /^Blocks/)).toBeDefined();
	});
});
