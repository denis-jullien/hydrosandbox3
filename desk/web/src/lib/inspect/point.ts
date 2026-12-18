// What a document's operating point says about one name: a state, a control, or a part's signal.

import { failed, type Model, type Point, type Unit } from './types';

/** The value of the scalar `name` at `point`: a control, a state of size 1, or `<part>.<signal>`. */
export function valueAt(point: Point, model: Model, name: string): number | null {
	const control = model.controls.findIndex((c) => c.name === name);
	if (control >= 0) return point.u[control] ?? null;
	let at = 0;
	for (const state of model.states) {
		if (state.name === name) return state.size === 1 ? (point.x[at] ?? null) : null;
		at += state.size;
	}
	if (failed(point.breakdown)) return null;
	const [part, signal] = [name.slice(0, name.indexOf('.')), name.slice(name.indexOf('.') + 1)];
	const values = point.breakdown.parts
		.find((p) => p.name === part)
		?.signals.find((s) => s.name === signal)?.values;
	return values?.length === 1 ? values[0] : null;
}

/** A part's own states at `point`, by their bare names. */
export function statesOf(
	point: Point,
	model: Model,
	part: string
): { name: string; values: number[]; unit: Unit }[] {
	const out = [];
	let at = 0;
	for (const state of model.states) {
		if (state.part === part)
			out.push({
				name: state.name.slice(part.length + 1),
				values: point.x.slice(at, at + state.size),
				unit: state.unit
			});
		at += state.size;
	}
	return out;
}

/**
 * The flight quantities of the state `x` of `model`, by the names a point's `flight` has: what
 * pycontrol's `flight` computes (Fossen 2011 eqs. 2.29-2.31, 2.56), here for a tick's state, which
 * a step carries without them. None for a model without the rigid-body states.
 */
export function flightAt(x: number[], model: Model): Record<string, number> | null {
	const offset: Record<string, number> = {};
	let at = 0;
	for (const state of model.states) {
		offset[state.name] = at;
		at += state.size;
	}
	if (!['position', 'q', 'nu'].every((name) => name in offset) || x.length < at) return null;
	const [q0, q1, q2, q3] = x.slice(offset.q, offset.q + 4);
	const nu = x.slice(offset.nu, offset.nu + 6);
	// the third row of R_b^n(q) = I + 2 q0 S(eps) + 2 S(eps)^2
	const down = [2 * (q1 * q3 - q0 * q2), 2 * (q0 * q1 + q2 * q3), 1 - 2 * (q1 * q1 + q2 * q2)];
	const roll = Math.atan2(down[1], down[2]);
	const pitch = -Math.asin(Math.min(1, Math.max(-1, down[0])));
	return {
		speed: nu[0],
		height: -x[offset.position + 2],
		roll,
		pitch,
		sideslip: nu[1],
		turn_rate: (nu[4] * Math.sin(roll) + nu[5] * Math.cos(roll)) / Math.cos(pitch),
		climb_rate: -(down[0] * nu[0] + down[1] * nu[1] + down[2] * nu[2])
	};
}

/**
 * Where `value` sits between `low` and `high`, 0 to 1, for a bar; null when it cannot be drawn
 * (no value, or no bound on a side). Outside the range it is clamped, and `outside` says so.
 */
export function position(
	low: number | null,
	high: number | null,
	value: number | null
): { at: number; outside: boolean } | null {
	if (value === null || low === null || high === null || !(high > low)) return null;
	const at = (value - low) / (high - low);
	return { at: Math.min(1, Math.max(0, at)), outside: at < 0 || at > 1 };
}
