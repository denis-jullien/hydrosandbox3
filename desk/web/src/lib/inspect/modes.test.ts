import { describe, expect, it } from 'vitest';
import { modes, symlog, ticks } from './modes';

const pole = (re: number, im = 0) => ({ re, im, unit: '1/s' });

describe('modes', () => {
	it('are one per pole, a conjugate pair once, in the order given', () => {
		const found = modes([
			pole(0.17),
			pole(0.1, 0.2),
			pole(0.1, -0.2),
			pole(-4, 3),
			pole(-4, -3),
			pole(-10)
		]);
		expect(found.map((m) => [m.re, m.im])).toEqual([
			[0.17, 0],
			[0.1, 0.2],
			[-4, 3],
			[-10, 0]
		]);
	});

	it('have a frequency, a damping ratio and a time constant', () => {
		const [oscillating, lag, growing] = modes([pole(-4, 3), pole(-4, -3), pole(-10), pole(0.5)]);
		expect(oscillating.frequency).toBeCloseTo(5 / (2 * Math.PI), 12); // |s| = 5 rad/s
		expect(oscillating.damping).toBeCloseTo(0.8, 12);
		expect(oscillating.time).toBeCloseTo(0.25, 12);
		expect(oscillating.stable).toBe(true);
		expect([lag.damping, lag.time, lag.stable]).toEqual([1, 0.1, true]);
		expect([growing.damping, growing.time, growing.stable]).toEqual([-1, 2, false]); // grows e-fold in 2 s
	});

	it('at the origin have neither damping nor a time constant, and are not stable', () => {
		const [integrator] = modes([pole(0)]);
		expect([integrator.damping, integrator.time, integrator.stable, integrator.frequency]).toEqual([
			null,
			null,
			false,
			0
		]);
	});
});

describe('the map axis', () => {
	it('is linear near zero and logarithmic beyond, odd and increasing', () => {
		expect(symlog(0)).toBe(0);
		expect(symlog(0.5)).toBe(0.5);
		expect(symlog(1)).toBe(1);
		expect(symlog(10)).toBe(2);
		expect(symlog(-100)).toBe(-3);
		const samples = [-60, -10, -1, -0.2, 0, 0.17, 1, 5, 52].map((v) => symlog(v));
		expect([...samples].sort((a, b) => a - b)).toEqual(samples);
	});

	it('has ticks at 0, ±1 and each decade it reaches', () => {
		expect(ticks(52)).toEqual([-10, -1, 0, 1, 10]);
		expect(ticks(0.3)).toEqual([-1, 0, 1]);
		expect(ticks(100)).toEqual([-100, -10, -1, 0, 1, 10, 100]);
	});
});
