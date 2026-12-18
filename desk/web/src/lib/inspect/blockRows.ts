// A block's page as one tree of rows, each a name, a value as designed (or at the operating point),
// the value at the tick on show and a unit. For any block its ports and its own numbers (a nested
// record under its type's name); before them, for the craft its operating point, its controls and
// its parts' states; for a part its share of the wrench, its signals, states and limits; for the MPC what the tick did, what a plan must satisfy, the horizon, the cost,
// the trim, the bounds and limits; for the observer its settings and its estimate.

import { number, quantity, range, time } from './format';
import { flightAt, statesOf, valueAt } from './point';
import type { Plotted } from './plotting';
import { stateIn, stepField, type Step } from './stepStore';
import {
	AXES,
	failed,
	type Block,
	type Controller,
	type Document,
	type Field,
	type Point,
	type Unit
} from './types';

export interface Row {
	id: string;
	/** The row it is under, null for a group. */
	parent: string | null;
	depth: number;
	/** Whether rows are under it: it opens and shuts. */
	holds: boolean;
	/** Whether it is open before anyone asks; a group is unless said, a row under one is not. */
	opened?: boolean;
	name: string;
	/** As designed, or at the operating point. */
	value: string;
	/** Under the value: the range it is in, how it is held, what it measures. */
	note?: string;
	/** At the tick on show, where the controller reports it. */
	now: string;
	unit: string;
	/** The live value is not the designed one: a knob was turned. */
	changed?: boolean;
	/** The tick did not satisfy it. */
	failing?: boolean;
	/** Where its live value is in a step (keys, element names or indices), and its unit there. */
	from?: { segments: string[]; unit: Unit };
	/** Its live value as a field the plots know, when it has one now. */
	plot?: Plotted;
	/** A range, and where the value sits in it. */
	within?: { low: number | null; high: number | null; value: number | null; live: number | null };
}

/** A cost row's role, as the page names the rows of that role. */
const ROLES: Record<string, string> = {
	state: 'of the state',
	control: 'of the controls',
	error: 'error from the trim',
	control_from_trim: 'control from its trim',
	rate: 'rate',
	offset: 'to its setpoint'
};

type Add = (parent: string | null, name: string, rest?: Partial<Row>) => string;

/** Where the scalar state `name` is in a step's `x`; nothing for a vector or no such state. */
function inState(document: Document, name: string, unit: Unit): Pick<Row, 'from'> {
	let at = 0;
	for (const state of document.model.states) {
		if (state.name === name)
			return state.size === 1 ? { from: { segments: ['x', String(at)], unit } } : {};
		at += state.size;
	}
	return {};
}

const written = (values: number[], unit: Unit): [string, string] => [
	values.map((v) => quantity(v, unit, 1e-12)[0]).join(', '),
	quantity(0, unit)[1]
];
/** A quantity as a cell, nothing for none. */
const cell = (value: number | null, unit: Unit): string =>
	value === null ? '' : quantity(value, unit, 1e-12)[0];

/** A field's value and its unit; a nested record's value is its type's name. */
function cells({ value, unit }: Field): [string, string] {
	const shown = unit ? quantity(0, unit)[1] : '';
	if (value === null || value === undefined) return ['none', ''];
	if (typeof value === 'number') return quantity(value, unit);
	if (!Array.isArray(value)) return [String(value), shown];
	if (value.length === 0) return ['none', ''];
	if (value.every((item) => typeof item === 'number')) return written(value as number[], unit);
	const text = value.map((item) =>
		Array.isArray(item)
			? `[${item.map((x) => (typeof x === 'number' ? number(x) : String(x))).join(', ')}]`
			: String(item)
	);
	return [text.join(' '), shown];
}

/** A value in its range: the value, the range under it with how it is held, a bar, the value now. */
function ranged(
	low: number | null,
	high: number | null,
	unit: Unit,
	value: number | null,
	live: number | null,
	held = ''
): Partial<Row> {
	const [span, shown] = range(low, high, unit);
	return {
		value: cell(value, unit),
		note: held ? `${span} · ${held}` : span,
		now: cell(live, unit),
		unit: shown,
		within: { low, high, value, live }
	};
}

/** What the tick did, what a plan must satisfy, the horizon, the cost, the trim, bounds and limits. */
function controllerRows(
	add: Add,
	controller: Controller,
	document: Document,
	point: Point | null,
	step: Step | null,
	held: boolean
) {
	const at = (name: string) => (point ? valueAt(point, document.model, name) : null);
	if (step) {
		const tick = add(null, held ? 'the tick held' : 'this tick', {
			now: `t ${time(step.time)}`,
			unit: 's'
		});
		if (step.noCommand) add(tick, 'no command', { now: step.noCommand, failing: true });
		add(tick, 'command from', { now: step.source || 'nothing solved' });
		add(tick, 'accepted', {
			now: step.accepted ? 'yes' : `no (status ${step.status})`,
			failing: !step.accepted,
			from: { segments: ['accepted'], unit: null }
		});
		add(tick, 'solve time', {
			now: number(step.solveTime * 1e3),
			unit: 'ms',
			from: { segments: ['solve_time'], unit: 's' }
		});
		if (step.observer) add(tick, 'observer', { now: `learnt nothing: ${step.observer}` });
	}
	const made = (name: string): string => {
		const value = step?.checks[name];
		return value === undefined ? '' : Number.isNaN(value) ? 'not made' : number(value);
	};
	const accepted = controller.acceptance ?? [];
	const others = Object.keys(step?.checks ?? {}).filter(
		(name) => !accepted.some((a) => a.check === name)
	);
	if (accepted.length || others.length) {
		const checks = add(null, accepted.length ? 'a plan is flown when' : 'checks');
		for (const a of accepted) {
			const value = step?.checks[a.check];
			add(checks, a.check, {
				value:
					a.limit !== null
						? `≤ ${number(a.limit)}`
						: a.tolerance === null
							? 'no limit'
							: `tolerance ${number(a.tolerance)}`,
				note: a.measure ?? 'not designed yet',
				now: made(a.check),
				failing: a.limit !== null && value !== undefined && value > a.limit,
				from: { segments: ['checks', a.check], unit: null }
			});
		}
		for (const name of others)
			add(checks, name, { now: made(name), from: { segments: ['checks', name], unit: null } });
	}

	const { duration, stages } = controller.horizon;
	const horizon = add(null, 'horizon');
	add(horizon, 'length', { value: number(duration), unit: 's' });
	add(horizon, 'stages', { value: String(stages), note: `of ${number(duration / stages)} s` });
	if (controller.terminal !== undefined) {
		const terminal = controller.terminal;
		add(horizon, 'terminal', {
			value:
				terminal === null
					? 'not designed yet'
					: terminal.kind === 'equality'
						? 'the plan ends on its trim'
						: `the plan ends inside e'Pe ≤ ${number(terminal.alpha ?? 0)}`,
			note: terminal === null ? undefined : `${terminal.gains} gain(s)`
		});
	}
	add(horizon, 'sources', { value: controller.sources.join(', ') });

	const cost = add(null, `cost (${controller.cost.length})`);
	const roles = new Set<string>();
	for (const row of controller.cost) {
		const role = ROLES[row.role];
		if (!roles.has(role)) {
			roles.add(role);
			add(cost, role, { opened: true });
		}
		const live = step?.tuning[`weight.${row.key}`] ?? null;
		add(`${cost}/${role}`, row.key, {
			name: row.name,
			value: number(row.weight),
			now: live === null ? '' : number(live),
			changed: live !== null && live !== row.weight,
			from: { segments: ['tuning', `weight.${row.key}`], unit: null }
		});
	}

	if (controller.trim) {
		const trim = add(null, `trim (${controller.trim.unknowns.length} unknowns)`);
		for (const u of controller.trim.unknowns)
			add(trim, u.name, {
				...ranged(u.low, u.high, u.unit, u.guess, step?.trim[u.name] ?? null),
				from: { segments: ['trim', u.name], unit: u.unit }
			});
		add(trim, 'steady rows', { value: String(controller.trim.steady), note: 'held exactly' });
		if (controller.trim.faces)
			add(trim, 'faces', {
				value: String(controller.trim.faces),
				note: 'of its admissible set, held exactly'
			});
	}
	if (controller.bounds.length) {
		const bounds = add(null, 'bounds');
		for (const b of controller.bounds)
			add(bounds, b.name, {
				...ranged(b.low, b.high, b.unit, at(b.name), step?.command[b.name] ?? null, 'hard'),
				from: { segments: ['command', b.name], unit: b.unit }
			});
	}
	if (controller.limits.length) {
		const limits = add(null, 'limits');
		for (const l of controller.limits) {
			const limit = document.model.limits.find((found) => found.name === l.name);
			const live = step ? stateIn(step, document.model.states, l.name) : null;
			add(limits, l.name, {
				...ranged(
					limit?.low ?? null,
					limit?.high ?? null,
					limit?.unit ?? null,
					at(l.name),
					live,
					l.hard ? 'hard' : 'soft'
				),
				...inState(document, l.name, limit?.unit ?? null)
			});
		}
		if (controller.limits.some((l) => !l.hard)) {
			add(limits, 'slack L1', { value: number(controller.slack.l1), note: 'weight' });
			add(limits, 'slack L2', { value: number(controller.slack.l2), note: 'weight' });
		}
	}
}

/** The observer's settings, its live knobs, and what it estimates at the tick. */
function observerRows(add: Add, observer: NonNullable<Controller['observer']>, step: Step | null) {
	const knob = (name: string): number | null => step?.tuning[name] ?? null;
	const settings = add(null, 'observer');
	add(settings, 'estimates', { value: observer.parameter });
	const constant = knob('observer.time_constant');
	add(settings, 'time constant', {
		value: number(observer.time_constant),
		now: constant === null ? '' : number(constant),
		changed: constant !== null && constant !== observer.time_constant,
		unit: 's',
		from: { segments: ['tuning', 'observer.time_constant'], unit: 's' }
	});
	const limits = add(null, 'limits');
	for (const axis of observer.axes) {
		const live = knob(`observer.limit.${axis.axis}`);
		add(limits, axis.axis, {
			value: axis.limit === null ? 'none' : number(axis.limit),
			now: live === null ? '' : number(live),
			changed: live !== null && live !== axis.limit,
			unit: axis.unit,
			from: { segments: ['tuning', `observer.limit.${axis.axis}`], unit: axis.unit }
		});
	}
	if (!step) return;
	const estimate = add(null, 'estimate', {
		now: step.observer ? 'learnt nothing' : '',
		note: step.observer || undefined
	});
	for (const axis of observer.axes) {
		const bound = knob(`observer.limit.${axis.axis}`) ?? axis.limit;
		const i = AXES.indexOf(axis.axis);
		const value = step.disturbance[i];
		add(estimate, axis.axis, {
			from: {
				segments: ['disturbance', i < 3 ? 'force' : 'torque', 'xyz'[i % 3]],
				unit: axis.unit
			},
			now: number(value, 1e-6 * Math.max(1, Math.abs(bound ?? 1))),
			note: bound === null ? undefined : `within ±${number(bound)}`,
			unit: axis.unit,
			within: bound === null ? undefined : { low: -bound, high: bound, value: null, live: value }
		});
	}
}

/** The craft at the operating point and at the tick: how it flies, its controls, its parts' states. */
function craftRows(add: Add, document: Document, point: Point, step: Step | null) {
	const { model } = document;
	const flying = step ? flightAt(step.x, model) : null;
	const controls = model.controls.map((control) => control.name);
	/** A quantity of the craft at the tick: a flight quantity, a control, a scalar state. */
	const live = (name: string): number | null => {
		if (!step) return null;
		if (flying && name in flying) return flying[name];
		if (controls.includes(name)) return step.u[controls.indexOf(name)] ?? null;
		return stateIn(step, model.states, name);
	};
	const flight = add(null, 'operating point', { value: point.label });
	for (const q of point.flight)
		add(flight, q.name, {
			value: cell(q.value, q.unit),
			now: cell(live(q.name), q.unit),
			unit: quantity(0, q.unit)[1]
		});
	if (point.trim) {
		// a trim that was solved: what it solved for, and how nearly steady it left the craft
		const solved = add(null, 'solved trim');
		for (const q of point.trim.values)
			add(solved, q.name, { value: cell(q.value, q.unit), unit: quantity(0, q.unit)[1] });
		add(solved, 'residual', {
			value: number(point.trim.residual),
			note: 'largest row left'
		});
	}
	const commanded = add(null, 'controls');
	model.controls.forEach((control, i) =>
		add(commanded, control.name, {
			value: cell(point.u[i] ?? null, control.unit),
			now: cell(live(control.name), control.unit),
			unit: quantity(0, control.unit)[1],
			from: { segments: ['u', String(i)], unit: control.unit }
		})
	);
	const scalars = model.states.filter((state) => state.part !== null && state.size === 1);
	if (scalars.length) {
		const states = add(null, "the parts' states");
		for (const state of scalars)
			add(states, state.name, {
				...inState(document, state.name, state.unit),
				value: cell(valueAt(point, model, state.name), state.unit),
				now: cell(live(state.name), state.unit),
				unit: quantity(0, state.unit)[1]
			});
	}
}

/** A part's share of the wrench, its signals, its states and its limits. */
function partRows(
	add: Add,
	block: Block,
	document: Document,
	point: Point | null,
	step: Step | null
) {
	const breakdown = point && !failed(point.breakdown) ? point.breakdown : null;
	const share = breakdown?.parts.find((part) => part.name === block.name) ?? null;
	const wrenchNow = step?.parts[block.name] ?? null;
	if (share || wrenchNow) {
		const sizes = [...(share?.wrench ?? []), ...(wrenchNow ?? [])].map(Math.abs);
		const floor = 1e-6 * Math.max(1, ...sizes);
		const wrench = add(null, 'wrench');
		AXES.forEach((axis, i) =>
			add(wrench, axis, {
				value: share ? number(share.wrench[i], floor) : '',
				now: wrenchNow ? number(wrenchNow[i], floor) : '',
				unit: i < 3 ? 'N' : 'N·m',
				from: { segments: [`part_${axis}`, block.name], unit: i < 3 ? 'N' : 'N·m' }
			})
		);
	}
	if (share?.signals.length) {
		const signals = add(null, 'signals');
		for (const signal of share.signals) {
			const [value, unit] = written(signal.values, signal.unit);
			add(signals, signal.name, { value, unit });
		}
	}
	if (!point) return;
	const live = (name: string): number | null =>
		step ? stateIn(step, document.model.states, name) : null;
	const own = statesOf(point, document.model, block.name);
	if (own.length) {
		const states = add(null, 'states');
		for (const state of own) {
			const [value, unit] = written(state.values, state.unit);
			const now = state.values.length === 1 ? live(`${block.name}.${state.name}`) : null;
			add(states, state.name, {
				value,
				unit,
				now: cell(now, state.unit),
				...inState(document, `${block.name}.${state.name}`, state.unit)
			});
		}
	}
	const held = document.model.limits.filter((limit) => limit.part === block.name);
	if (held.length) {
		const limits = add(null, 'limits');
		for (const limit of held)
			add(limits, limit.name.slice(block.name.length + 1), {
				...ranged(
					limit.low,
					limit.high,
					limit.unit,
					valueAt(point, document.model, limit.name),
					live(limit.name)
				),
				...inState(document, limit.name, limit.unit)
			});
	}
}

/** The rows of `block`'s page, a row before the rows under it. `held`: the tick is one held. */
export function blockRows(
	block: Block,
	document: Document,
	point: Point | null,
	step: Step | null,
	held = false
): Row[] {
	const rows: Row[] = [];
	const depths = new Map<string, number>();
	const add: Add = (parent, name, rest = {}) => {
		const id = parent === null ? name : `${parent}/${name}`;
		const depth = parent === null ? 0 : depths.get(parent)! + 1;
		depths.set(id, depth);
		rows.push({ id, parent, depth, holds: false, name, value: '', now: '', unit: '', ...rest });
		return id;
	};
	const controller = document.controller ?? null;
	if (block.role === 'mpc' && controller)
		controllerRows(add, controller, document, point, step, held);
	else if (block.role === 'observer' && controller?.observer)
		observerRows(add, controller.observer, step);
	else if (block.role === 'craft' && point) craftRows(add, document, point, step);
	else if (block.role === 'part') partRows(add, block, document, point, step);

	if (block.inputs.length || block.outputs.length) {
		const ports = add(null, 'ports');
		for (const [side, list] of [
			['in', block.inputs],
			['out', block.outputs]
		] as const)
			for (const port of list)
				add(ports, `${side} ${port.name}`, {
					name: port.name,
					value: `${side} · ${port.flow}${port.size > 1 ? ` (${port.size})` : ''}`,
					unit: port.unit ? quantity(0, port.unit)[1] : ''
				});
	}
	if (block.fields.length) {
		const under = (parent: string, fields: Field[], knobs: boolean) => {
			for (const field of fields) {
				const [value, unit] = cells(field);
				// a host's number under its live knob's name: the knob's value beside it
				const live = knobs ? (step?.tuning[field.name] ?? null) : null;
				const id = add(parent, field.name, {
					value,
					unit,
					now: live === null ? '' : quantity(live, field.unit)[0],
					changed: live !== null && live !== field.value,
					...(knobs ? { from: { segments: ['tuning', field.name], unit: field.unit } } : {})
				});
				if (field.fields) under(id, field.fields, false);
			}
		};
		under(add(null, block.type), block.fields, block.role === 'host');
	}
	const parents = new Set(rows.map((row) => row.parent));
	return rows.map((row) => ({
		...row,
		holds: parents.has(row.id),
		// a live value that is a field of the step can be plotted
		...(row.from && row.now !== ''
			? {
					plot: {
						field: stepField(...row.from.segments),
						label: `${block.name} ${row.name}`,
						unit: row.from.unit ?? ''
					}
				}
			: {})
	}));
}

/**
 * The rows on show: those under nothing shut. A row that holds others is open as it says
 * (`opened`; a group unless said, a row under one not), until `toggled` says otherwise.
 */
export function shownRows(rows: Row[], toggled: ReadonlySet<string>): (Row & { open: boolean })[] {
	const open = new Map<string, boolean>();
	const out = [];
	for (const row of rows) {
		if (row.parent !== null && !open.get(row.parent)) continue;
		const mine = row.holds && (row.opened ?? row.depth === 0) !== toggled.has(row.id);
		open.set(row.id, mine);
		out.push({ ...row, open: mine });
	}
	return out;
}
