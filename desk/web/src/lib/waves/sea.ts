// The sea from /fcs/waves (fcs_interfaces/WaveField): fcs-sim's WaveField in TypeScript, for the
// water shader's uniforms and the HUD. One steady set of Airy components (a new sea replaces the
// old at once): η = Σ a cos(ω t − k (xN cos μ + yE sin μ) + φ). World NED: xN north, yE east; μ
// from north toward east.

export interface WaveSetData {
    amplitude: number[]; omega: number[]; k: number[]; direction: number[]; phase: number[];
}

export interface SeaData {
    current: WaveSetData;
    model: string; heightM: number; periodS: number; directionDeg: number; gamma: number;
    components: number; seed: number;
}

const EMPTY: WaveSetData = { amplitude: [], omega: [], k: [], direction: [], phase: [] };

export const CALM: SeaData = {
    current: EMPTY, model: 'none', heightM: 0, periodS: 0, directionDeg: 0, gamma: 0, components: 0, seed: 0,
};

function waveSet(m: any): WaveSetData {
    return {
        amplitude: Array.from(m.amplitude_m ?? []), omega: Array.from(m.omega_radps ?? []),
        k: Array.from(m.wavenumber_radpm ?? []), direction: Array.from(m.direction_rad ?? []),
        phase: Array.from(m.phase_rad ?? []),
    };
}

export function seaFromMessage(msg: any): SeaData {
    return {
        current: waveSet(msg.current),
        model: msg.model, heightM: msg.height_m, periodS: msg.period_s,
        directionDeg: msg.direction_deg, gamma: msg.gamma, components: msg.components, seed: msg.seed,
    };
}

// Per wave set: each component's cos μ, sin μ (sets are replaced, never mutated, when a new sea arrives).
const trigCache = new WeakMap<WaveSetData, { c: Float64Array; s: Float64Array }>();
function trigOf(set: WaveSetData): { c: Float64Array; s: Float64Array } {
    let t = trigCache.get(set);
    if (!t) {
        const n = set.amplitude.length;
        t = { c: new Float64Array(n), s: new Float64Array(n) };
        for (let i = 0; i < n; i++) {
            t.c[i] = Math.cos(set.direction[i]);
            t.s[i] = Math.sin(set.direction[i]);
        }
        trigCache.set(set, t);
    }
    return t;
}

/** η at NED (xN, yE), time t: the Airy sum. Called thousands of times a frame on the CPU (the hull's
 *  contact test, the emitters' waterline): no allocation, each component's direction cosines cached. */
export function elevation(sea: SeaData, xN: number, yE: number, t: number): number {
    const set = sea.current;
    const n = set.amplitude.length;
    if (n === 0) return 0;
    const { c, s } = trigOf(set);
    let eta = 0;
    for (let i = 0; i < n; i++) {
        eta += set.amplitude[i] * Math.cos(set.omega[i] * t - set.k[i] * (xN * c[i] + yE * s[i]) + set.phase[i]);
    }
    return eta;
}
