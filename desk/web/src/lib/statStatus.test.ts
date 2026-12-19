import { describe, expect, it } from 'vitest';
import { statStatusLook } from './statStatus';

describe('the INS card shows the HS sample status name', () => {
    it.each([
        [0, 'MEASURED', 'text-emerald-600'],
        [1, 'COASTING', 'text-amber-600'],
        [2, 'ACQUIRING', 'text-amber-600'],
        [3, 'OK', 'text-emerald-600'],
        [4, 'INVALID', 'text-red-600'],
    ])('value %i is %s in %s', (value, text, color) => {
        expect(statStatusLook(value)).toEqual({ text, color });
    });
    it('an unknown value shows its number in a neutral colour', () => {
        expect(statStatusLook(7)).toEqual({ text: '7', color: 'text-slate-500' });
    });
    it('no value: a dash is left to the card', () => {
        expect(statStatusLook(undefined)).toEqual({ text: undefined, color: 'text-slate-500' });
    });
});
