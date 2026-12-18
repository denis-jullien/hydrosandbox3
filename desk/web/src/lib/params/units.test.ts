import { describe, expect, it } from 'vitest';
import { displayUnit } from './units';

// ROS quantities are SI (angles in rad); people read degrees. The only display rule kept in the webgui:
// a unit counted in radians is shown in degrees. Everything else as the node declares it.
describe('displayUnit', () => {
    it('radians shown as degrees, the value scaled', () => {
        expect(displayUnit('rad')).toEqual({ unit: '°', scale: Math.PI / 180 });
        expect(displayUnit('rad/s')).toEqual({ unit: '°/s', scale: Math.PI / 180 });
        expect(displayUnit('rad/s²')).toEqual({ unit: '°/s²', scale: Math.PI / 180 });
    });
    it('every other unit as declared', () => {
        for (const u of ['m', 'm/s', 'N·m', '(rev/s)/(m/s)', 'radius', '']) expect(displayUnit(u)).toEqual({ unit: u, scale: 1 });
    });
});
