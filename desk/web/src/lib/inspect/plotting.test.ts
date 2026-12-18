import { get } from 'svelte/store';
import { beforeEach, describe, expect, it } from 'vitest';
import { flattenMessage, topicPrefix } from '$lib/stores/flatten';
import { graphConfig } from '$lib/stores/graph-config';
import { plot, PLOT } from './plotting';
import { STEP_TOPIC, stepField } from './stepStore';

describe("a step's field, as the plots name it", () => {
	// as @foxglove/rosmsg2-serialization decodes a ControllerStep (the fields a row can point at)
	const message = {
		header: { stamp: { sec: 12, nanosec: 0 }, frame_id: '' },
		epoch: 7n,
		step: 240n,
		document: 'a23d237b93284070',
		no_command: '',
		x: Float64Array.from([0, 0, -0.2]),
		u: Float64Array.from([27.5]),
		source: 'plan',
		status: 0,
		accepted: true,
		observer: '',
		solve_time: 0.004,
		check_names: ['residual', 'terminal'],
		checks: Float64Array.from([0.004, 1e-7]),
		command_names: ['shaft_speed'],
		command: Float64Array.from([27.5]),
		solved: Float64Array.from([27.4]),
		setpoint_names: ['height'],
		setpoint: Float64Array.from([0.2]),
		reference_names: ['height'],
		reference: Float64Array.from([0.2]),
		trim_names: ['height', 'pitch'],
		trim: Float64Array.from([0.2, 0.02]),
		disturbance: { force: { x: 1, y: 0, z: 3 }, torque: { x: 0, y: 5, z: 0 } },
		tuning_names: ['weight.height', 'observer.limit.surge'],
		tuning: Float64Array.from([400, 30]),
		part_names: ['body', 'Main'],
		part_surge: Float64Array.from([-8, -16]),
		part_sway: Float64Array.from([0, 0]),
		part_heave: Float64Array.from([363, -456]),
		part_roll: Float64Array.from([0, 0]),
		part_pitch: Float64Array.from([-4, -91]),
		part_yaw: Float64Array.from([0, 0]),
		coriolis: { force: { x: 0, y: 0, z: 0 }, torque: { x: 0, y: 0, z: 0 } }
	};
	const fields = flattenMessage(topicPrefix(STEP_TOPIC), message)!;

	it("is telemetry's own: every place a row points at is a field of the flattened message", () => {
		const places: [string[], number][] = [
			[['part_heave', 'Main'], -456],
			[['checks', 'residual'], 0.004],
			[['trim', 'pitch'], 0.02],
			[['command', 'shaft_speed'], 27.5],
			[['tuning', 'weight.height'], 400],
			[['tuning', 'observer.limit.surge'], 30],
			[['disturbance', 'torque', 'y'], 5],
			[['x', '2'], -0.2],
			[['u', '0'], 27.5],
			[['solve_time'], 0.004],
			[['accepted'], 1]
		];
		for (const [segments, value] of places)
			expect(fields[stepField(...segments)], segments.join('.')).toBe(value);
		expect(stepField('part_heave', 'Main')).toBe('fcs_controller_step_part_heave_Main');
	});
});

describe('a value sent to the plots', () => {
	beforeEach(() => graphConfig.reset());
	const plots = () => get(graphConfig).plots;

	it('goes to the plot titled Controller, made when there is none, and is there once', () => {
		const before = plots().length;
		const heave = { field: 'fcs_controller_step_part_heave_Main', label: 'Main heave', unit: 'N' };
		plot(heave);
		expect(plots()).toHaveLength(before + 1);
		const made = plots().find((found) => found.title === PLOT)!;
		expect(made.series).toEqual([{ key: heave.field, label: 'Main heave', units: 'N' }]);
		plot(heave);
		plot({ field: 'fcs_controller_step_checks_residual', label: 'MPC residual', unit: '' });
		expect(plots()).toHaveLength(before + 1);
		expect(
			plots()
				.find((found) => found.title === PLOT)!
				.series.map((s) => s.key)
		).toEqual([heave.field, 'fcs_controller_step_checks_residual']);
	});
});
