import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { parseText } from './parse';
import { flightAt, position, statesOf, valueAt } from './point';

const sifly = parseText(readFileSync('src/lib/inspect/fixtures/sifly-tracking.json', 'utf8'));
const [point] = sifly.points;

describe('a point', () => {
	it('gives a control, a state and a signal by name', () => {
		expect(valueAt(point, sifly.model, 'shaft_speed')).toBeCloseTo(27.51, 2); // a control
		expect(valueAt(point, sifly.model, 'shaft.speed')).toBeCloseTo(27.51, 2); // a state, settled on it
		expect(valueAt(point, sifly.model, 'shaft.rate')).toBeCloseTo(0, 9); // a signal
		expect(valueAt(point, sifly.model, 'elevator_P.angle')).toBeCloseTo(
			valueAt(point, sifly.model, 'elevator_P_cmd')!,
			9
		);
		expect(valueAt(point, sifly.model, 'nu')).toBeNull(); // six numbers: no one value
		expect(valueAt(point, sifly.model, 'nowhere.signal')).toBeNull();
	});

	it("gives a part's own states", () => {
		expect(statesOf(point, sifly.model, 'shaft').map((s) => [s.name, s.unit])).toEqual([
			['speed', 'rev/s']
		]);
		expect(statesOf(point, sifly.model, 'shaft')[0].values[0]).toBeCloseTo(27.51, 2);
		expect(statesOf(point, sifly.model, 'Main')).toEqual([]);
	});
});

describe('the flight quantities of a state', () => {
	// every operating point pycontrol and the exporter wrote: a turn, a solved trim, SiFly's trims
	const fixtures = [
		'document-craft',
		'document-regulating',
		'document-tracking',
		'sifly-mpc',
		'sifly-tracking'
	].map((name) => parseText(readFileSync(`src/lib/inspect/fixtures/${name}.json`, 'utf8')));

	it("are pycontrol's: computed here from a point's state, they are what the document says", () => {
		let compared = 0;
		for (const { model, points } of fixtures)
			for (const point of points) {
				const found = flightAt(point.x, model)!;
				for (const q of point.flight) {
					expect(found[q.name], `${point.label}: ${q.name}`).toBeCloseTo(q.value!, 9);
					compared++;
				}
			}
		expect(compared).toBeGreaterThan(40);
	});

	it('are computed in a turn and a bank too', () => {
		const { model } = fixtures[0];
		const x = model.states.flatMap((state) =>
			state.name === 'q'
				? [Math.cos(0.1), Math.sin(0.1), 0, 0] // rolled 0.2 rad
				: state.name === 'nu'
					? [3, 0.5, 0, 0, 0, 0.4]
					: state.name === 'position'
						? [0, 0, -1.5]
						: Array.from({ length: state.size }, () => 0)
		);
		const found = flightAt(x, model)!;
		expect(found.roll).toBeCloseTo(0.2, 12);
		expect(found.pitch).toBeCloseTo(0, 12);
		expect(found.height).toBe(1.5);
		expect(found.sideslip).toBe(0.5);
		expect(found.turn_rate).toBeCloseTo(0.4 * Math.cos(0.2), 12);
		expect(found.climb_rate).toBeCloseTo(-0.5 * Math.sin(0.2), 12); // sway, rolled, goes down
	});

	it("are none for a state that is not the whole model's", () => {
		const { model, points } = fixtures[0];
		expect(flightAt(points[0].x.slice(0, 5), model)).toBeNull();
	});
});

describe('a marker on a range', () => {
	it('is where the value sits, clamped and flagged outside', () => {
		expect(position(0, 70, 27.5)).toEqual({ at: 27.5 / 70, outside: false });
		expect(position(-1, 1, 3)).toEqual({ at: 1, outside: true });
		expect(position(-1, 1, -1)).toEqual({ at: 0, outside: false });
	});

	it('is not drawn without a value or a bound on each side', () => {
		expect(position(0, null, 5)).toBeNull();
		expect(position(0, 70, null)).toBeNull();
		expect(position(1, 1, 1)).toBeNull();
	});
});
