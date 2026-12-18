// A linearisation's poles as an engineer reads them: each mode's frequency, damping and how fast
// it decays or grows, and where to draw it on a map that spans several decades.

import type { Linear } from './types';

export interface Mode {
	re: number;
	/** Not negative: a conjugate pair is one mode. */
	im: number;
	stable: boolean;
	/** |s|/2π, Hz; 0 for a pole at the origin. */
	frequency: number;
	/** -re/|s|: 1 for a real stable pole, negative for an unstable one; null at the origin. */
	damping: number | null;
	/** 1/|re| s: the time constant of a decay, or of a growth; null on the imaginary axis. */
	time: number | null;
}

const ON_AXIS = 1e-9;

/** One mode per pole, a conjugate pair once, in the document's order (least stable first). */
export function modes(poles: Linear['poles']): Mode[] {
	return poles
		.filter((p) => p.im > -1e-12)
		.map((p) => {
			const im = Math.abs(p.im) < 1e-12 ? 0 : p.im;
			const size = Math.hypot(p.re, im);
			return {
				re: p.re,
				im,
				stable: p.re < -ON_AXIS,
				frequency: size / (2 * Math.PI),
				damping: size < ON_AXIS ? null : -p.re / size,
				time: Math.abs(p.re) < ON_AXIS ? null : 1 / Math.abs(p.re)
			};
		});
}

/**
 * A signed logarithm, linear within ±`linear`: poles at 0.2 and at -50 1/s both readable on one
 * axis. Odd, increasing, 0 at 0, ±1 at ±`linear`.
 */
export function symlog(value: number, linear = 1): number {
	const size = Math.abs(value) / linear;
	return Math.sign(value) * (size <= 1 ? size : 1 + Math.log10(size));
}

/** Tick values for a symlog axis reaching ±`reach`: 0, ±linear, then each decade. */
export function ticks(reach: number, linear = 1): number[] {
	const out = [0];
	for (let t = linear; t <= Math.max(reach, linear) * 1.0001; t *= 10) out.push(t, -t);
	return out.sort((a, b) => a - b);
}
