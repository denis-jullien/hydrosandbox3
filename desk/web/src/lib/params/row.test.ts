import { describe, expect, it } from 'vitest';
import { parseUnit } from './row';

// A trailing [unit] in a parameter's name is its unit (the controller's height[m], speed[m/s]).
describe('parseUnit', () => {
    it('splits a trailing [unit] off the label', () => {
        expect(parseUnit('height[m]')).toEqual({ label: 'height', unit: 'm' });
        expect(parseUnit('turn_rate[°/s]')).toEqual({ label: 'turn_rate', unit: '°/s' });
        expect(parseUnit('speed [m/s]')).toEqual({ label: 'speed', unit: 'm/s' });
    });
    it('leaves a label without one as it is', () => {
        expect(parseUnit('gamma')).toEqual({ label: 'gamma', unit: '' });
        expect(parseUnit('a[b]c')).toEqual({ label: 'a[b]c', unit: '' });
    });
});
