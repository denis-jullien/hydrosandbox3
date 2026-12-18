// How a matrix of a linearisation is drawn as a map: each entry a cell shaded by its size on a
// logarithmic scale (the entries of an A matrix span decades), coloured by its sign.

/** Entries this many decades under the largest are as faint as a cell gets. */
export const DECADES = 4;
const FAINTEST = 0.1;

/** The largest size of an entry; 0 for an empty or all-zero matrix. */
export const largest = (matrix: number[][]): number =>
	Math.max(0, ...matrix.flatMap((row) => row.map(Math.abs)));

/**
 * How strongly the entry `value` is shaded, 0 to 1, in a matrix whose largest entry is `most`: 1 for
 * the largest, falling by the decade to `FAINTEST` at `DECADES` under it; 0 for a zero (or noise
 * twelve decades down), which is left blank.
 */
export function shade(value: number, most: number): number {
	const size = Math.abs(value);
	if (most <= 0 || size <= 1e-12 * most) return 0;
	const under = -Math.log10(size / most); // decades under the largest
	return Math.max(FAINTEST, 1 - ((1 - FAINTEST) * Math.min(under, DECADES)) / DECADES);
}

/**
 * An entry written to fit a cell of the map: its sign, and as many of three digits as four
 * characters hold (`-456`, `-17`, `.96`, `-.03`, `3e-3`), the zero before a point left out. Nothing
 * for a zero or for noise under `floor`. The numbers in full are the table's.
 */
export function brief(value: number, floor = 0): string {
	if (Math.abs(value) <= floor) return '';
	let text = '';
	for (let digits = 3; digits > 0; digits--)
		for (const written of [
			Number(value.toPrecision(digits)).toString(),
			value.toExponential(digits - 1).replace('e+', 'e')
		]) {
			text = written.replace(/^(-?)0\./, '$1.');
			if (text.length <= 4) return text;
		}
	return text;
}
