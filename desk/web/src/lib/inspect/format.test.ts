import { describe, expect, it } from 'vitest';
import { number, pole, quantity, range, time } from './format';

describe('the inspector writes', () => {
	it('a number at four significant digits, never -0, noise as 0', () => {
		expect(number(0.012640443796)).toBe('0.01264');
		expect(number(-0)).toBe('0');
		expect(number(-1e-19, 1e-12)).toBe('0');
		expect(number(820702.3)).toBe('820700');
	});

	it('a number that must fit a slot in as many digits as fit, never cut', () => {
		expect(number(-27.44, 0, 8)).toBe('-27.44'); // as anywhere else where it fits
		expect(number(5.731e-10, 0, 8)).toBe('5.73e-10'); // cut, it would read 0.5731
		expect(number(-5.731e-10, 0, 8)).toBe('-5.7e-10');
		expect(number(-0.0001234, 0, 8)).toBe('-1.23e-4');
		expect(number(123456789, 0, 8)).toBe('1.235e+8');
		expect(number(-1e-19, 1e-12, 8)).toBe('0');
		for (const sign of [1, -1])
			for (let exponent = -320; exponent <= 307; exponent++) {
				const value = sign * 5.7315 * 10 ** exponent;
				const text = number(value, 0, 8);
				expect(text.length, text).toBeLessThanOrEqual(8);
				expect(Math.abs(Number(text) / value - 1), text).toBeLessThan(0.1);
			}
		expect(quantity(1e-11, 'rad', 0, 8)).toEqual(['5.73e-10', '°']);
	});

	it('a time to the millisecond: two ticks never read the same, however late', () => {
		expect(time(12.5)).toBe('12.500');
		expect(time(4812.35)).not.toBe(time(4812.4));
		expect(time(4812.35)).toBe('4812.350');
	});

	it('an angle in degrees, anything else in its own unit, a missing bound as none', () => {
		expect(quantity(Math.PI / 9, 'rad')).toEqual(['20', '°']);
		expect(quantity(0.5, 'rad/s')).toEqual(['28.65', '°/s']);
		expect(quantity(27.5164, 'rev/s')).toEqual(['27.52', 'rev/s']);
		expect(quantity(400, null)).toEqual(['400', '']);
		expect(quantity(null, 'N')).toEqual(['none', '']);
	});

	it('a range with an absent side unbounded', () => {
		expect(range(-0.349066, 0.349066, 'rad')).toEqual(['-20 .. 20', '°']);
		expect(range(0, null, 'rev/s')).toEqual(['0 .. ∞', 'rev/s']);
		expect(range(null, 0.349066, 'rad')).toEqual(['-∞ .. 20', '°']); // the unit, with no low side
	});

	it('a pole, a conjugate pair once', () => {
		expect(pole(-10, 0)).toBe('-10');
		expect(pole(-4.6601, -2.981)).toBe('-4.66 ± 2.981j');
	});
});
