import { describe, expect, it } from 'vitest';
import { brief, DECADES, largest, shade } from './matrix';

describe("a matrix entry's shade", () => {
	it('is full for the largest, fainter by the decade, never invisible for an entry that is there', () => {
		expect(shade(50, 50)).toBe(1);
		expect(shade(-50, 50)).toBe(1); // the sign is the colour's, not the shade's
		expect(shade(5, 50)).toBeCloseTo(1 - 0.9 / DECADES);
		expect(shade(0.5, 50)).toBeCloseTo(1 - 1.8 / DECADES);
		expect(shade(50e-4, 50)).toBeCloseTo(0.1);
		expect(shade(50e-9, 50)).toBeCloseTo(0.1); // further down: as faint, still there
	});

	it('is none for a zero, for noise, and in a matrix of zeros', () => {
		expect(shade(0, 50)).toBe(0);
		expect(shade(1e-14, 50)).toBe(0);
		expect(shade(0, 0)).toBe(0);
	});

	it('is of the largest size in the matrix', () => {
		expect(
			largest([
				[1, -50],
				[0.2, 3]
			])
		).toBe(50);
		expect(largest([])).toBe(0);
	});
});

describe('an entry written in its cell', () => {
	it('has its sign and what of three digits four characters hold', () => {
		expect(
			[-455.9, -16.5, 0.9573, -0.02774, 12.27, 1, -50, 1234, 12345, 0.0028, 1e-7].map((v) =>
				brief(v)
			)
		).toEqual(['-456', '-17', '.957', '-.03', '12.3', '1', '-50', '1230', '1e4', '.003', '1e-7']);
	});

	it('is longer only where nothing shorter says it, and blank for a zero or noise', () => {
		expect(brief(-0.0028)).toBe('-3e-3');
		expect(brief(0)).toBe('');
		expect(brief(1e-14, 1e-12)).toBe('');
	});
});
