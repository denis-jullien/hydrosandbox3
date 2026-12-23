// The sea of the plant from /fcs/plant/sea (hs_interfaces/PlantSea): the page's twin of the core.
// η = Σ a cos ψ, ψ = k (xN cos χ + yE sin χ) − ω t + φ, k = ω² / g (deep water): `Sea._phase` and
// `Sea._height` of src/hydrosandbox/sea/sea.py. World NED: xN north, yE east; χ, the direction that
// the waves go toward, from north toward east. A change of sea is the weighted sum of the two seas
// (`plant/fade.py`). A fixture that the core writes holds the page to it (sea.test.ts).

/** G_MS2 of the core (src/hydrosandbox/sea/sea.py). */
export const G_MS2 = 9.80665;
/** The largest count of components of the plant, the two seas of a fade together (SEA_ROWS of
 *  src/hydrosandbox/solver/sea_step.py). */
export const SEA_ROWS = 1024;

export interface WaveSetData {
    amplitude: Float64Array; omega: Float64Array; k: Float64Array; direction: Float64Array; phase: Float64Array;
    /** k cos χ and k sin χ. */
    kN: Float64Array; kE: Float64Array;
}

export interface SeaData {
    before: WaveSetData; after: WaveSetData;
    fadeStartS: number; fadeLengthS: number;
    /** The sea after the fade: significant height 4 √m0 (one component: 2 a), the energy period
     *  Σ a² T / Σ a², the direction toward of the mean energy. */
    kind: 'calm' | 'regular' | 'irregular'; heightM: number; periodS: number; directionDeg: number;
}

type Numbers = ArrayLike<number>;
export interface SeaTableMsg { amplitude_m: Numbers; omega_rads: Numbers; toward_rad: Numbers; phase_rad: Numbers }
export interface PlantSeaMsg { before: SeaTableMsg; after: SeaTableMsg; fade_start_s: number; fade_length_s: number }

export function waveSet(m: SeaTableMsg): WaveSetData {
    const amplitude = Float64Array.from(m.amplitude_m), omega = Float64Array.from(m.omega_rads);
    const direction = Float64Array.from(m.toward_rad), phase = Float64Array.from(m.phase_rad);
    const n = amplitude.length;
    if (omega.length !== n || direction.length !== n || phase.length !== n) throw new Error('a sea table with arrays of different lengths');
    const k = omega.map((w) => (w * w) / G_MS2);
    return { amplitude, omega, k, direction, phase, kN: k.map((v, i) => v * Math.cos(direction[i])), kE: k.map((v, i) => v * Math.sin(direction[i])) };
}

const EMPTY = waveSet({ amplitude_m: [], omega_rads: [], toward_rad: [], phase_rad: [] });

function seaOf(before: WaveSetData, after: WaveSetData, fadeStartS: number, fadeLengthS: number): SeaData {
    let e = 0, et = 0, en = 0, ee = 0;
    after.amplitude.forEach((a, i) => {
        const a2 = a * a;
        e += a2;
        et += (a2 * 2 * Math.PI) / after.omega[i];
        en += a2 * Math.cos(after.direction[i]);
        ee += a2 * Math.sin(after.direction[i]);
    });
    const regular = after.amplitude.length === 1;
    const deg = (Math.atan2(ee, en) * 180) / Math.PI;
    return {
        before, after, fadeStartS, fadeLengthS,
        kind: e === 0 ? 'calm' : regular ? 'regular' : 'irregular',
        heightM: regular ? 2 * after.amplitude[0] : 4 * Math.sqrt(e / 2),
        periodS: e === 0 ? 0 : et / e, directionDeg: e === 0 ? 0 : (deg + 360) % 360,
    };
}

export const CALM: SeaData = seaOf(EMPTY, EMPTY, 0, 0);

export const seaFromMessage = (m: PlantSeaMsg): SeaData =>
    seaOf(waveSet(m.before), waveSet(m.after), m.fade_start_s, m.fade_length_s);

/** The weight of the sea after the fade at sim time t (`Fade._weight`). */
export function fadeWeight(sea: SeaData, t: number): number {
    return sea.fadeLengthS === 0 ? 1 : Math.min(1, Math.max(0, (t - sea.fadeStartS) / sea.fadeLengthS));
}

function setHeight(s: WaveSetData, xN: number, yE: number, t: number): number {
    let eta = 0;
    for (let i = 0; i < s.amplitude.length; i++) {
        eta += s.amplitude[i] * Math.cos(s.kN[i] * xN + s.kE[i] * yE - s.omega[i] * t + s.phase[i]);
    }
    return eta;
}

/** η at NED (xN, yE), sim time t: the sum of all components (`Sea.height_m` of `Fade.at(t)`). */
export function elevation(sea: SeaData, xN: number, yE: number, t: number): number {
    const w = fadeWeight(sea, t);
    return (w < 1 ? (1 - w) * setHeight(sea.before, xN, yE, t) : 0) + (w > 0 ? w * setHeight(sea.after, xN, yE, t) : 0);
}

/** A height (m) that the sea does not pass: Σ a, or 2 Hs if that is less. Σ a of a sea of hundreds of
 *  components is many times Hs, and a test against it skips nothing. A crest above 2 Hs has the
 *  probability e⁻³² in a linear sea (Rayleigh: e^(−8 (c / Hs)²)). */
export function heightBound(sea: SeaData): number {
    let sum = 0, bound = 0;
    for (const s of [sea.before, sea.after]) {
        let e = 0;
        sum = 0;
        for (const a of s.amplitude) { sum += Math.abs(a); e += a * a; }
        bound = Math.max(bound, Math.min(sum, 8 * Math.sqrt(e / 2)));
    }
    return bound;
}
