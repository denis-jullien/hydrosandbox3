import { get } from 'svelte/store';
import { describe, expect, it } from 'vitest';
import {
	decodeStep,
	history,
	HISTORY,
	lasted,
	latestStep,
	liveValue,
	nearest,
	NotAStep,
	outcome,
	remembered,
	shownSpan,
	KEPT,
	standing,
	stateIn,
	stepIntake,
	type Step
} from './stepStore';

// as @foxglove/rosmsg2-serialization decodes a ControllerStep
const message = (over: Record<string, unknown> = {}) => ({
	header: { stamp: { sec: 12, nanosec: 500_000_000 }, frame_id: '' },
	epoch: 7n,
	step: 240n,
	document: 'a23d237b93284070',
	no_command: '',
	x: Float64Array.from([0, 0, -0.2, 27.5]),
	u: Float64Array.from([-0.05, 27.5]),
	source: 'plan',
	status: 0,
	accepted: true,
	observer: '',
	solve_time: 0.004,
	check_names: ['residual', 'gap'],
	checks: Float64Array.from([1e-6, NaN]),
	command_names: ['elevator_P_cmd', 'shaft_speed'],
	command: Float64Array.from([-0.05, 27.4]),
	solved: Float64Array.from([-0.06, 27.3]),
	setpoint_names: ['height', 'speed'],
	setpoint: Float64Array.from([0.25, 6]),
	reference_names: ['height'],
	reference: Float64Array.from([0.21]),
	trim_names: ['height', 'pitch'],
	trim: Float64Array.from([0.2, 0.02]),
	disturbance: { force: { x: 1, y: 0, z: 3 }, torque: { x: 0, y: 5, z: 0 } },
	tuning_names: ['weight.height'],
	tuning: Float64Array.from([400]),
	part_names: ['body', 'Main'],
	part_surge: Float64Array.from([-8, -16.5]),
	part_sway: Float64Array.from([0, 0]),
	part_heave: Float64Array.from([363, -456]),
	part_roll: Float64Array.from([0, 0]),
	part_pitch: Float64Array.from([-4.1, -91]),
	part_yaw: Float64Array.from([0, 0]),
	coriolis: { force: { x: 0, y: -40, z: 0 }, torque: { x: 0, y: 0, z: 2 } },
	...over
});

describe('a step', () => {
	it('is a decoded message with its values by name', () => {
		const step = decodeStep(message());
		expect([step.epoch, step.step, step.time]).toEqual([7, 240, 12.5]);
		expect(step.command).toEqual({ elevator_P_cmd: -0.05, shaft_speed: 27.4 });
		expect(step.solved.shaft_speed).toBe(27.3);
		expect(step.checks.residual).toBe(1e-6);
		expect(step.checks.gap).toBeNaN();
		expect(step.trim).toEqual({ height: 0.2, pitch: 0.02 });
		expect(step.disturbance).toEqual([1, 0, 3, 0, 5, 0]);
		expect(step.tuning['weight.height']).toBe(400);
		expect([step.source, step.accepted, step.noCommand, step.solveTime]).toEqual([
			'plan',
			true,
			'',
			0.004
		]);
		expect(step.x).toEqual([0, 0, -0.2, 27.5]);
	});

	it("has each part's wrench, the six axes in order; none from a controller that sends none", () => {
		const step = decodeStep(message());
		expect(step.parts).toEqual({
			body: [-8, 0, 363, 0, -4.1, 0],
			Main: [-16.5, 0, -456, 0, -91, 0]
		});
		expect(step.coriolis).toEqual([0, -40, 0, 0, 0, 2]); // the rigid body's own, no part's
		const older = message() as Record<string, unknown>;
		for (const key of Object.keys(older)) if (key.startsWith('part_')) delete older[key];
		expect(decodeStep(older).parts).toEqual({});
	});

	it('is refused, with the reason, when an axis has not a value for each part', () => {
		expect(() => decodeStep(message({ part_names: ['body', 'Main', 'Mast'] }))).toThrow(
			new NotAStep('part_surge has 2 values for 3 parts')
		);
		expect(() => decodeStep(message({ part_yaw: Float64Array.from([0, 0, 0]) }))).toThrow(
			new NotAStep('part_yaw has 3 values for 2 parts')
		);
		expect(() => decodeStep(message({ part_surge: undefined }))).toThrow(
			new NotAStep('part_surge has no values for 2 parts')
		);
	});

	it('gives a port its live value: a setpoint as asked, a reference as tracked, a command as answered', () => {
		const step = decodeStep(message());
		const port = (flow: string, carries: string) =>
			({ name: carries, flow, carries, size: 1, unit: null }) as never;
		expect(liveValue(step, port('command', 'shaft_speed'))).toBe(27.4);
		expect(liveValue(step, port('setpoint', 'height'))).toBe(0.25); // what was asked
		expect(liveValue(step, port('reference', 'height'))).toBe(0.21); // what the MPC tracked, slewed
		expect(liveValue(step, port('reference', 'speed'))).toBe(6); // no reference of that name: the setpoint
		expect(liveValue(step, port('signal', 'shaft.speed'))).toBeNull();
		expect(liveValue(step, port('command', 'unknown'))).toBeNull();
		// a held state a host drives: as the model was given it
		const states = [
			{ name: 'position', size: 3 },
			{ name: 'shaft.speed', size: 1 }
		];
		expect(liveValue(step, port('command', 'shaft.speed'), states)).toBe(27.5);
	});

	it("gives a scalar state by the document's layout", () => {
		const step = decodeStep(message());
		const states = [
			{ name: 'position', size: 3 },
			{ name: 'shaft.speed', size: 1 }
		];
		expect(stateIn(step, states, 'shaft.speed')).toBe(27.5);
		expect(stateIn(step, states, 'position')).toBeNull();
		expect(stateIn(step, states, 'nowhere')).toBeNull();
	});
});

describe('the intake', () => {
	it('hands on the latest step once per frame, however many arrive', () => {
		const frames: (() => void)[] = [];
		let clock = 1000;
		const take = stepIntake(
			(flush) => frames.push(flush),
			() => clock
		);
		latestStep.set(null);
		take(decodeStep(message({ step: 1n })));
		clock = 1040;
		take(decodeStep(message({ step: 2n })));
		expect(frames).toHaveLength(1); // one frame asked for
		expect(get(latestStep)).toBeNull();
		frames.shift()!();
		expect(get(latestStep)).toMatchObject({ step: { step: 2 }, at: 1040 });
		take(decodeStep(message({ step: 3n })));
		expect(frames).toHaveLength(1); // and again for the next
	});
});

describe('the history', () => {
	const at = (time: number, over: Record<string, unknown> = {}): Step => ({
		...decodeStep(message(over)),
		time
	});

	it('keeps every tick of the last 60 s, oldest first', () => {
		let kept: Step[] = [];
		for (let k = 0; k <= 1400; k++) kept = remembered(kept, at(k * 0.05));
		expect(kept.at(-1)!.time).toBeCloseTo(70, 9);
		expect(kept[0].time).toBeGreaterThan(70 - HISTORY);
		expect(kept[0].time).toBeLessThanOrEqual(70 - HISTORY + 0.05 + 1e-9);
		expect(kept).toHaveLength(1200);
	});

	it('is bounded when time does not advance: a tick given again replaces the last', () => {
		// a controller that sends no command is handed the same sample again and says so each time
		let kept: Step[] = [at(0)];
		for (let k = 0; k < 5000; k++) kept = remembered(kept, at(0, { no_command: 'no state yet' }));
		expect(kept).toHaveLength(1);
		expect(kept[0].noCommand).toBe('no state yet');
		// and by count, whatever the times: 60 s of a 1 kHz controller is not kept whole
		kept = [];
		for (let k = 0; k < KEPT + 500; k++) kept = remembered(kept, at(k * 0.001));
		expect(kept).toHaveLength(KEPT);
		expect(kept.at(-1)!.time).toBeCloseTo((KEPT + 499) * 0.001);
	});

	it('shows a stretch that ends where the newest tick does, so the newest is inside it', () => {
		let kept: Step[] = [];
		for (let k = 0; k <= 40; k++) kept = remembered(kept, at(k * 0.05));
		const [from, to] = shownSpan(kept);
		expect(to - from).toBe(60);
		expect(to).toBeCloseTo(2.05); // the last tick, 2.0 s, lasts one period
		expect(kept.at(-1)!.time).toBeLessThan(to);
		expect(shownSpan([at(3)])).toEqual([3.05 - 60, 3.05]); // alone, a usual period
		expect(shownSpan([])).toEqual([-60, 0]);
	});

	it('draws each tick until the next, and leaves a gap where ticks are missing', () => {
		const every = (times: number[]) => lasted(times.map((time) => at(time)));
		const close = (durations: number[], expected: number[]) => {
			expect(durations).toHaveLength(expected.length);
			durations.forEach((duration, i) => expect(duration, `tick ${i}`).toBeCloseTo(expected[i]));
		};
		close(every([1, 1.05, 1.1]), [0.05, 0.05, 0.05]); // the newest: a usual period
		// two seconds of ticks are missing after 1.1: it is not drawn over them
		close(every([1, 1.05, 1.1, 3.1, 3.15, 3.2]), [0.05, 0.05, 0.05, 0.05, 0.05, 0.05]);
		// a late tick is not a missing one
		close(every([1, 1.05, 1.12, 1.15]), [0.05, 0.07, 0.03, 0.05]);
		close(every([3]), [0.05]);
		expect(every([])).toEqual([]);
		// and the stretch shown ends a usual period after the newest, whatever came before it
		expect(shownSpan([at(1), at(1.05), at(1.1), at(9)])[1]).toBeCloseTo(9.05);
	});

	it('starts over on a new epoch, another document, or time going back', () => {
		const kept = [at(1), at(1.05)];
		expect(remembered(kept, at(1.1))).toHaveLength(3);
		expect(remembered(kept, at(0, { epoch: 8n }))).toHaveLength(1);
		expect(remembered(kept, at(1.1, { document: 'bbbb' }))).toHaveLength(1);
		expect(remembered(kept, at(0.5))).toHaveLength(1); // a reset in the same epoch
	});

	it('finds the tick nearest a time, for a click on the strip', () => {
		const kept = [at(1), at(1.05), at(1.1)];
		expect(nearest(kept, 1.06)!.time).toBe(1.05);
		expect(nearest(kept, 9)!.time).toBe(1.1);
		expect(nearest([], 1)).toBeNull();
	});

	it('says what each tick did', () => {
		expect(outcome(at(1))).toBe('accepted');
		expect(outcome(at(1, { accepted: false, source: 'last plan' }))).toBe('fallback');
		expect(outcome(at(1, { no_command: 'the adapter has no state yet' }))).toBe('none');
	});

	it('has every step, even those a frame never showed', () => {
		const frames: (() => void)[] = [];
		const take = stepIntake((flush) => frames.push(flush));
		history.set([]);
		for (const k of [1n, 2n, 3n])
			take({ ...decodeStep(message({ step: k })), time: Number(k) * 0.05 });
		frames.shift()!();
		expect(get(history).map((step) => step.step)).toEqual([1, 2, 3]);
		expect(get(latestStep)!.step.step).toBe(3);
	});
});

describe('what is on show', () => {
	const step = (document: string): Step => decodeStep(message({ document }));
	const live = { id: 'aaaa', source: 'topic' as const };
	const file = { id: 'aaaa', source: 'file' as const };

	it('is live while its own steps arrive, whether it came from the controller or a file', () => {
		expect(standing(live, { step: step('aaaa'), at: 1000 }, 1500)).toEqual({ kind: 'live' });
		expect(standing(file, { step: step('aaaa'), at: 1000 }, 1500)).toEqual({ kind: 'live' });
	});

	it('says for how long its steps have stopped', () => {
		expect(standing(live, { step: step('aaaa'), at: 1000 }, 8200)).toEqual({
			kind: 'silent',
			seconds: 7
		});
	});

	it('says when the steps arriving belong to another document', () => {
		expect(standing(file, { step: step('bbbb'), at: 1000 }, 1500)).toEqual({ kind: 'other' });
	});

	it('is a file, or waits for the controller, when no step belongs to it', () => {
		expect(standing(file, null, 5000)).toEqual({ kind: 'file' });
		expect(standing(file, { step: step('bbbb'), at: 1000 }, 9000)).toEqual({ kind: 'file' });
		expect(standing(live, null, 5000)).toEqual({ kind: 'waiting' });
		expect(standing(null, null, 5000)).toEqual({ kind: 'nothing' });
	});
});
