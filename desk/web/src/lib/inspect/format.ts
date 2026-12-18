// How the inspector writes a document's numbers: four significant digits, never "-0", and a
// quantity counted in radians in degrees (the web GUI's one display rule, params/units). A weight,
// a gain or a matrix entry has no unit and is shown as it is.

import { displayUnit } from '$lib/params/units';
import type { Unit } from './types';

/**
 * A plain number: four significant digits, noise below `floor` as 0. Where it must fit in `width`
 * characters (8 at least) and four digits do not, as many as do, with an exponent when that keeps
 * more of them: a number is never cut.
 */
export function number(value: number, floor = 0, width = Infinity): string {
	if (Math.abs(value) <= floor) return '0';
	let text = '';
	for (let digits = 4; digits > 0; digits--)
		for (text of [Number(value.toPrecision(digits)).toString(), value.toExponential(digits - 1)])
			if (text.length <= width) return text === '-0' ? '0' : text;
	return text;
}

/** A time, s, to the millisecond: two ticks never read the same, however late in a run. */
export const time = (seconds: number): string => seconds.toFixed(3);

/** A quantity in its displayed unit: `["12.5", "°"]` for 0.2182 rad. */
export function quantity(
	value: number | null,
	unit: Unit,
	floor = 0,
	width = Infinity
): [string, string] {
	if (value === null) return ['none', ''];
	if (unit === null) return [number(value, floor, width), ''];
	const shown = displayUnit(unit);
	return [number(value / shown.scale, floor / shown.scale, width), shown.unit];
}

/** A range in its displayed unit, an absent side unbounded: `["-20 .. 20", "°"]`. */
export function range(low: number | null, high: number | null, unit: Unit): [string, string] {
	const [a] = quantity(low, unit);
	const [b] = quantity(high, unit);
	return [
		`${low === null ? '-∞' : a} .. ${high === null ? '∞' : b}`,
		unit === null ? '' : displayUnit(unit).unit
	];
}

/** A pole as text: `-4.66 ± 2.98j`, a conjugate pair once. */
export function pole(re: number, im: number): string {
	return Math.abs(im) < 1e-12 ? number(re) : `${number(re)} ± ${number(Math.abs(im))}j`;
}
