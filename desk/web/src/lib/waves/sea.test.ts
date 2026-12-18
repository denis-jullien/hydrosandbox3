import { describe, expect, it } from 'vitest';
import { CALM, elevation, seaFromMessage, type SeaData, type WaveSetData } from './sea';

// Golden values from fcs-sim (WaveField.from_arrays(...).elevation_at): three steady components.
const SET = {
    amplitude: [0.1, 0.06, 0.03], omega: [2.0, 3.1, 4.5],
    k: [0.4077471967380224, 0.9796126401630989, 2.0642201834862384],
    direction: [0.3, 3.141592653589793, 2.8], phase: [0.7, 1.9, 4.0],
};
const ETA: [number, number, number, number][] = [
    [0.0, 0.0, 3.0, 0.11020180554900084],
    [4.0, -2.0, 6.5, 0.13859872562973777],
    [-8.0, 3.0, 11.0, 0.02744708801232312],
    [20.0, 5.0, 9.0, -0.03006316749126068],
    [1.5, 1.5, 30.0, -0.15487477803814287],
];

function message(s: typeof SET) {
    return {
        current: {
            amplitude_m: s.amplitude, omega_radps: s.omega, wavenumber_radpm: s.k,
            direction_rad: s.direction, phase_rad: s.phase,
        },
        model: 'jonswap', height_m: 0.1, period_s: 1.5, direction_deg: 180, gamma: 3.3,
        components: 3, seed: 0,
    };
}

describe('sea', () => {
    it('matches fcs-sim elevations', () => {
        const sea = seaFromMessage(message(SET));
        for (const [x, y, t, eta] of ETA) expect(elevation(sea, x, y, t)).toBeCloseTo(eta, 9);
    });

    it('is calm without a message', () => {
        expect(elevation(CALM, 3, 4, 5)).toBe(0);
    });

    it('reads the parameterisation as published', () => {
        const sea = seaFromMessage(message(SET));
        expect(sea).toMatchObject({ model: 'jonswap', heightM: 0.1, periodS: 1.5, directionDeg: 180, gamma: 3.3, components: 3, seed: 0 });
        expect(sea.current.amplitude).toEqual(SET.amplitude);
    });
});

// elevation() is called thousands of times a frame on the CPU (the hull's contact test, the emitters'
// waterline): its fast form must equal the plain sum term by term.
describe('elevation (the CPU sum)', () => {
    function reference(sea: SeaData, xN: number, yE: number, t: number): number {
        const s = sea.current;
        let eta = 0;
        for (let i = 0; i < s.amplitude.length; i++) {
            const mu = s.direction[i];
            eta += s.amplitude[i] * Math.cos(s.omega[i] * t - s.k[i] * (xN * Math.cos(mu) + yE * Math.sin(mu)) + s.phase[i]);
        }
        return eta;
    }
    const set = (n: number, seed: number): WaveSetData => {
        let r = seed;
        const rnd = () => ((r = (r * 16807) % 2147483647) / 2147483647);
        const arr = (f: () => number) => Array.from({ length: n }, f);
        return { amplitude: arr(() => 0.02 * rnd()), omega: arr(() => 1 + 5 * rnd()), k: arr(() => 0.1 + 3 * rnd()),
            direction: arr(() => 6.28 * rnd()), phase: arr(() => 6.28 * rnd()) };
    };
    it('equals the plain sum', () => {
        const sea: SeaData = { ...CALM, current: set(64, 11) };
        for (let k = 0; k < 50; k++) {
            const xN = 40 * Math.sin(k * 1.7), yE = 40 * Math.cos(k * 2.3), t = 3 + 0.37 * k;
            expect(elevation(sea, xN, yE, t)).toBeCloseTo(reference(sea, xN, yE, t), 12);
        }
    });
});
