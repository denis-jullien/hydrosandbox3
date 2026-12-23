import { describe, expect, it } from 'vitest';
import { DEFAULT_WIND_DIR_DEG, windDirection } from './wind';

describe('windDirection', () => {
    it('follows the sea direction (NED degrees, toward) in three space (x = E, z = −N)', () => {
        const [nx, ny, nz] = windDirection({ kind: 'irregular', directionDeg: 0 });
        expect(nx).toBeCloseTo(0); expect(ny).toBe(0); expect(nz).toBeCloseTo(-1);   // toward north
        const [ex, , ez] = windDirection({ kind: 'irregular', directionDeg: 90 });
        expect(ex).toBeCloseTo(1); expect(ez).toBeCloseTo(0);                       // toward east
    });
    it('falls back to the default direction for a calm or invalid sea', () => {
        const d = windDirection({ kind: 'irregular', directionDeg: DEFAULT_WIND_DIR_DEG });
        expect(windDirection({ kind: 'calm', directionDeg: 0 })).toEqual(d);
        expect(windDirection({ kind: 'irregular', directionDeg: Number.NaN })).toEqual(d);
    });
});
