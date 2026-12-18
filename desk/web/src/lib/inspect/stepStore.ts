// The running controller, tick by tick: `fcs/controller/step` (fcs_interfaces/ControllerStep) as a
// Step, the latest one handed on at most once per animation frame, and how what is on show stands
// to it. A step belongs to a document by its id: live values are shown only on that document.

import { fieldName, topicPrefix } from '$lib/stores/flatten';
import { writable } from 'svelte/store';
import type { Flow, Port } from './types';

export const STEP_TOPIC = '/fcs/controller/step';
/** The plots' name for the value at `segments` of a step (`part_heave`, `Main`): telemetry's. */
export const stepField = (...segments: string[]): string =>
	fieldName(topicPrefix(STEP_TOPIC), ...segments);
export const DOCUMENT_TOPIC = '/fcs/controller/document';

export interface Step {
	epoch: number;
	step: number;
	/** Simulation time of the measurement, s. */
	time: number;
	/** The id of the document these values belong to; empty when the controller has none. */
	document: string;
	/** Why this tick sent no command; empty when it sent one. */
	noCommand: string;
	x: number[];
	u: number[];
	source: string;
	status: number;
	accepted: boolean;
	/** Why the observer learnt nothing this tick; empty when it did. */
	observer: string;
	/** s */
	solveTime: number;
	checks: Record<string, number>;
	command: Record<string, number>;
	solved: Record<string, number>;
	setpoint: Record<string, number>;
	reference: Record<string, number>;
	/** The last verified plan's trim; empty before the first. */
	trim: Record<string, number>;
	/** surge, sway, heave (N), roll, pitch, yaw (N·m) */
	disturbance: number[];
	/** The live knobs, named as the tuning.* parameters. */
	tuning: Record<string, number>;
	/**
	 * Each part's wrench on the controller's model at this tick's state, with the parameters it
	 * predicts with: surge, sway, heave (N), roll, pitch, yaw (N·m), by part. Empty when the
	 * controller reports none.
	 */
	parts: Record<string, number[]>;
	/**
	 * The rigid body's own Coriolis wrench there, which the equations of motion apply and no part
	 * adds: with the parts' sum it is the net wrench.
	 */
	coriolis: number[];
}

const named = (names: ArrayLike<string>, values: ArrayLike<number>): Record<string, number> => {
	const out: Record<string, number> = {};
	for (let i = 0; i < names.length && i < values.length; i++) out[names[i]] = Number(values[i]);
	return out;
};

/** A message that is no step, and why: it is dropped, and the next one is read. */
export class NotAStep extends Error {}

const PART_AXES = ['part_surge', 'part_sway', 'part_heave', 'part_roll', 'part_pitch', 'part_yaw'];

/**
 * The six per-axis arrays of a step as one wrench per part; none from a controller that sends none.
 * An axis with another count than the parts' is refused: a wrench is six numbers or it is not shown.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function partsOf(m: any): Record<string, number[]> {
	const names = Array.from((m.part_names ?? []) as ArrayLike<string>);
	if (names.length)
		for (const axis of PART_AXES)
			if (m[axis]?.length !== names.length)
				throw new NotAStep(
					`${axis} has ${m[axis]?.length ?? 'no'} values for ${names.length} parts`
				);
	return Object.fromEntries(
		names.map((name, i) => [name, PART_AXES.map((axis) => Number(m[axis][i]))])
	);
}

/** A decoded ControllerStep message (64-bit integers as BigInt, arrays typed) as a Step. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function decodeStep(m: any): Step {
	const wrench = (w: any): number[] =>
		[w.force.x, w.force.y, w.force.z, w.torque.x, w.torque.y, w.torque.z].map(Number);
	return {
		epoch: Number(m.epoch),
		step: Number(m.step),
		time:
			Number(m.header.stamp.sec) +
			Number(m.header.stamp.nanosec ?? m.header.stamp.nsec ?? 0) * 1e-9,
		document: m.document,
		noCommand: m.no_command,
		x: Array.from(m.x, Number),
		u: Array.from(m.u, Number),
		source: m.source,
		status: Number(m.status),
		accepted: Boolean(m.accepted),
		observer: m.observer,
		solveTime: Number(m.solve_time),
		checks: named(m.check_names, m.checks),
		command: named(m.command_names, m.command),
		solved: named(m.command_names, m.solved),
		setpoint: named(m.setpoint_names, m.setpoint),
		reference: named(m.reference_names, m.reference),
		trim: named(m.trim_names, m.trim),
		disturbance: wrench(m.disturbance),
		tuning: named(m.tuning_names, m.tuning),
		parts: partsOf(m),
		coriolis: wrench(m.coriolis)
	};
}

/** The latest step, and when it arrived (wall clock, ms). */
export const latestStep = writable<{ step: Step; at: number } | null>(null);

/** How far back the ticks are kept, s of the controller's time. */
export const HISTORY = 60;
/** And how many at most: 60 s at 200 Hz. Time alone does not bound a history. */
export const KEPT = 12_000;

/** How long a lone tick is drawn, s: a controller's usual period. */
export const TICK = 0.05;

/** What a tick did, for the strip: flew a plan it accepted, flew a fallback, or sent no command. */
export type Outcome = 'accepted' | 'fallback' | 'none';
export const outcome = (step: Step): Outcome =>
	step.noCommand ? 'none' : step.accepted ? 'accepted' : 'fallback';

/**
 * Every tick of the last `HISTORY` seconds, oldest first, `KEPT` at most: one controller's, in one
 * epoch. A step of another epoch or document, or one that goes back in time (a simulation reset),
 * starts over. A step at the time of the last one replaces it: a controller that sends no command
 * is given the same sample again and again, and says so each time.
 */
export function remembered(history: Step[], step: Step): Step[] {
	const last = history.at(-1);
	if (
		last &&
		(last.epoch !== step.epoch || last.document !== step.document || step.time < last.time)
	)
		history = [];
	if (last && history.length && last.time === step.time) history = history.slice(0, -1);
	const recent = history.findIndex((old) => old.time > step.time - HISTORY);
	const from = recent < 0 ? history.length : Math.max(recent, history.length - (KEPT - 1));
	return [...history.slice(from), step];
}

/** Past this many usual periods from a tick to the next, ticks are missing between them. */
const LONGEST = 1.5;

/**
 * How long each kept tick lasted, s, as a strip draws it: until the next one, the newest a usual
 * period (the median from one tick to the next; `TICK` for a lone tick). Where ticks are missing
 * nothing is known of what was flown: the tick before is drawn a usual period, and a gap is left.
 */
export function lasted(history: Step[]): number[] {
	const between = history.slice(1).map((step, i) => step.time - history[i].time);
	const usual = between.length
		? [...between].sort((a, b) => a - b)[(between.length - 1) >> 1]
		: TICK;
	return [...between, usual]
		.slice(0, history.length)
		.map((time) => (time > LONGEST * usual ? usual : time));
}

/**
 * The stretch of time a strip of the history shows, `[from, to]`, `HISTORY` long: it ends where
 * the newest tick does, so the newest tick is inside it.
 */
export function shownSpan(history: Step[]): [number, number] {
	const last = history.at(-1);
	if (!last) return [-HISTORY, 0];
	const to = last.time + lasted(history).at(-1)!;
	return [to - HISTORY, to];
}

/** The kept tick nearest to `time`; null when none is kept. */
export function nearest(history: Step[], time: number): Step | null {
	let best: Step | null = null;
	for (const step of history)
		if (best === null || Math.abs(step.time - time) < Math.abs(best.time - time)) best = step;
	return best;
}

/** The ticks kept; a new array at most once per frame. */
export const history = writable<Step[]>([]);

/**
 * Takes steps as they arrive and hands them on once per frame: a 20 Hz controller redraws the view
 * at most as often as the screen does, and never once per message. Every step is kept in the
 * history, though only the latest is shown.
 */
export function stepIntake(
	schedule: (flush: () => void) => void = (flush) => requestAnimationFrame(flush),
	now: () => number = Date.now
) {
	let pending: { step: Step; at: number } | null = null;
	let kept: Step[] = [];
	let scheduled = false;
	return (step: Step) => {
		pending = { step, at: now() };
		kept = remembered(kept, step);
		if (scheduled) return;
		scheduled = true;
		schedule(() => {
			scheduled = false;
			latestStep.set(pending);
			history.set(kept);
		});
	};
}

/** How what is on show stands to the running controller. */
export type Standing =
	| { kind: 'nothing' } // no document on show
	| { kind: 'file' } // a file, and no step that belongs to it
	| { kind: 'waiting' } // the live document, no step yet
	| { kind: 'live' }
	| { kind: 'silent'; seconds: number } // its steps stopped (wall clock: the controller runs on simulation time)
	| { kind: 'other' }; // steps arrive, of another document

/** A step older than this (wall clock, ms) no longer counts as live. */
export const SILENT_AFTER = 2000;

export function standing(
	shown: { id: string; source: 'file' | 'topic' } | null,
	last: { step: Step; at: number } | null,
	now: number
): Standing {
	if (!shown) return { kind: 'nothing' };
	const fresh = last !== null && now - last.at < SILENT_AFTER;
	if (last && last.step.document === shown.id)
		return fresh
			? { kind: 'live' }
			: { kind: 'silent', seconds: Math.round((now - last.at) / 1000) };
	if (fresh) return { kind: 'other' };
	return shown.source === 'file' ? { kind: 'file' } : { kind: 'waiting' };
}

/** Which flows have a live value on their ports: what the controller is asked and what it answers. */
export const LIVE_FLOWS: ReadonlySet<Flow> = new Set<Flow>(['command', 'setpoint', 'reference']);

/**
 * A port's live value, or null: a setpoint as it was asked, a reference as the controller tracked
 * it (a host's output), a command as it was answered; a command port that carries a state of the
 * model (a held shaft a host drives) shows that state as the model was given it (`states`: the
 * document's layout).
 */
export function liveValue(
	step: Step,
	port: Port,
	states: { name: string; size: number }[] = []
): number | null {
	if (port.flow === 'command')
		return step.command[port.carries] ?? stateIn(step, states, port.carries);
	if (port.flow === 'setpoint')
		return step.setpoint[port.carries] ?? step.reference[port.carries] ?? null;
	if (port.flow === 'reference')
		return step.reference[port.carries] ?? step.setpoint[port.carries] ?? null;
	return null;
}

/** The scalar state `name` of the model in a step's `x`, by the document's state layout. */
export function stateIn(
	step: Step,
	states: { name: string; size: number }[],
	name: string
): number | null {
	let at = 0;
	for (const state of states) {
		if (state.name === name) return state.size === 1 ? (step.x[at] ?? null) : null;
		at += state.size;
	}
	return null;
}
