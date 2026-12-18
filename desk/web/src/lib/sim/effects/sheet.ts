// The strut spray sheet (Chapman 1971: a smooth continuous sheet climbing the strut and breaking up
// only after leaving its trailing edge): per emitter, a history of its contact state is sampled at
// t − age, and each point of the wetted band (k = 0 waterline … 1 top) follows a ballistic path from
// the trailing edge — exit speed 0.8·U·(1 − 0.2k) at a launch profile's elevation / splay: v2's two
// fanned sheets (20° → 45°, fanned aft 15° → 40° to each side) or one inline sheet (the rooster tail,
// horizontal at the waterline → 28° at the top, no splay: the flows down both sides rejoin at the
// edge — the default). The fluid spray emits from the spawn grid (the sheet at its first ages);
// sheetPointAt is its ballistic reference.
// Pure maths.
import { Vector3 } from 'three';
import { froudeRamp } from './sprayMath';

const G = 9.81;
const DEG = Math.PI / 180;
const GRAVITY = new Vector3(0, -G, 0);
/** Beyond this past its newest entry a history has stopped (the strut left the water). */
const STALE = 0.05;

export interface SheetState {
    time: number;
    /** Waterline contact point (world). */
    point: Vector3;
    /** Strut point velocity (world). */
    velocity: Vector3;
    /** Downstream along the chord, up along the span, the side normal (world, unit). */
    chordDir: Vector3;
    up: Vector3;
    sideDir: Vector3;
    flowSpeed: number;
    chord: number;
    thickness: number;
}

const copyState = (s: SheetState): SheetState => ({
    ...s, point: s.point.clone(), velocity: s.velocity.clone(), chordDir: s.chordDir.clone(), up: s.up.clone(), sideDir: s.sideDir.clone(),
});

/** One entry per frame, newest last; sampled by time with interpolation of point and velocity. */
export class EmissionHistory {
    private readonly entries: SheetState[] = [];
    constructor(private readonly capacity = 96) {}

    push(s: SheetState): void {
        // Back in the water after a dry spell: start afresh (no rows interpolated across the gap).
        const last = this.entries[this.entries.length - 1];
        if (last && s.time - last.time > STALE) this.entries.length = 0;
        this.entries.push(copyState(s));
        if (this.entries.length > this.capacity) this.entries.shift();
    }

    clear(): void {
        this.entries.length = 0;
    }

    /** The state at `time` into `out` (allocation-free); false when there is none. */
    sampleInto(time: number, out: SheetState): boolean {
        const e = this.entries;
        if (e.length === 0 || time < e[0].time) return false;
        const last = e[e.length - 1];
        let a = last, b = last, f = 0;
        if (time >= last.time) {
            if (time - last.time > STALE) return false;                        // stopped emitting
        } else {
            let i = e.length - 1;
            while (i > 0 && e[i - 1].time > time) i--;
            a = e[i - 1];
            b = e[i];
            f = (time - a.time) / Math.max(b.time - a.time, 1e-9);
        }
        const near = f < 0.5 ? a : b;
        out.time = time;
        out.point.copy(a.point).lerp(b.point, f);
        out.velocity.copy(a.velocity).lerp(b.velocity, f);
        out.chordDir.copy(near.chordDir);
        out.up.copy(near.up);
        out.sideDir.copy(near.sideDir);
        out.flowSpeed = a.flowSpeed + (b.flowSpeed - a.flowSpeed) * f;
        out.chord = near.chord;
        out.thickness = near.thickness;
        return true;
    }

    sample(time: number): SheetState | null {
        const out = emptyState();
        return this.sampleInto(time, out) ? out : null;
    }
}

export const emptyState = (): SheetState => ({
    time: 0, point: new Vector3(), velocity: new Vector3(), chordDir: new Vector3(), up: new Vector3(), sideDir: new Vector3(),
    flowSpeed: 0, chord: 0, thickness: 0,
});

/** Height of the wetted band the sheet leaves from (m): ½ chord ≤ 0.3 m, × the Froude ramp. */
export function bandHeight(s: SheetState): number {
    if (!(s.flowSpeed > 0) || !(s.chord > 0)) return 0;
    return Math.min(0.5 * s.chord, 0.3) * froudeRamp(s.flowSpeed / Math.sqrt(G * s.chord));
}

/** World launch velocity of band point k on `side` (±1); `boost` (the intensity ×) raises it. */
/** Launch profile: elevation (°) and sideways splay (°) at the band's foot (0) and top (1). */
export interface Launch { theta0: number; theta1: number; splay0: number; splay1: number }
/** v2's two fanned sheets (one per side of the strut). */
export const FAN_LAUNCH: Launch = { theta0: 20, theta1: 45, splay0: 15, splay1: 40 };
/** One inline sheet: the flows down both sides of the strut rejoin at its trailing edge and leave aft
 *  in its plane (the rooster tail of the eFoil photos), low: its foot level with the water, so the
 *  sheet rises out of the surface rather than over a gap. */
export const INLINE_LAUNCH: Launch = { theta0: 0, theta1: 28, splay0: 0, splay1: 0 };

export function launchVelocity(s: SheetState, k: number, side: number, boost: number, out: Vector3, launch: Launch = INLINE_LAUNCH): Vector3 {
    const theta = (launch.theta0 + (launch.theta1 - launch.theta0) * k) * DEG;
    const phi = (launch.splay0 + (launch.splay1 - launch.splay0) * k) * DEG * side;
    const speed = 0.8 * s.flowSpeed * (1 - 0.2 * k) * (1 + 0.15 * Math.log2(Math.max(boost, 1)));
    const c = Math.cos(theta);
    return out.copy(s.chordDir).multiplyScalar(Math.cos(phi) * c).addScaledVector(s.sideDir, Math.sin(phi) * c)
        .addScaledVector(s.up, Math.sin(theta)).multiplyScalar(speed).add(s.velocity);
}

const _v = new Vector3();


interface EmitterLike {
    id: number; point: Vector3; pointVelocity: Vector3; chordDir: Vector3; spanDir: Vector3; sideDir: Vector3;
    flowSpeed: number; chord: number; thickness: number;
}
const _state = emptyState();
/** One history entry per emitter this frame (by id), the span pointed up. */
export function feedHistories(list: readonly EmitterLike[], histories: EmissionHistory[], time: number): void {
    for (const e of list) {
        const h = (histories[e.id] ??= new EmissionHistory());
        _state.time = time;
        _state.point.copy(e.point);
        _state.velocity.copy(e.pointVelocity);
        _state.chordDir.copy(e.chordDir);
        _state.up.copy(e.spanDir);
        if (_state.up.y < 0) _state.up.negate();
        _state.sideDir.copy(e.sideDir);
        _state.flowSpeed = e.flowSpeed;
        _state.chord = e.chord;
        _state.thickness = e.thickness;
        h.push(_state);
    }
}

/** Band point k of a sheet at `age` (s), or null (no history then / below the ramp). */
/** The spawn grid's band positions (k = c / (SPAWN_K − 1)) and ages (s): where parcels are born
 *  (spray.ts interpolates it at a parcel's band position and breakup age). */
export const SPAWN_K = 4;
export const SPAWN_AGES: readonly number[] = Array.from({ length: 5 }, (_, i) => 0.02 + (i / 4) * (0.25 - 0.02));
const _grid = emptyState();
/** The sheet at the spawn grid's nodes into `out` from float `base`: per (age a, band c) at
 *  (a·SPAWN_K + c)·6 the position xyz then the velocity xyz; ages older than the history repeat the
 *  last row that exists; false when even the youngest age has no state. Allocation-free. */
export function spawnGrid(history: EmissionHistory, now: number, side: number, boost: number, out: Float32Array, base: number, launch: Launch = INLINE_LAUNCH): boolean {
    const row = SPAWN_K * 6;
    for (let a = 0; a < SPAWN_AGES.length; a++) {
        const age = SPAWN_AGES[a];
        const at = base + a * row;
        const band = history.sampleInto(now - age, _grid) ? bandHeight(_grid) : 0;
        if (band <= 0) {
            if (a === 0) return false;
            out.copyWithin(at, at - row, at);
            continue;
        }
        for (let c = 0; c < SPAWN_K; c++) {
            const k = c / (SPAWN_K - 1);
            launchVelocity(_grid, k, side, boost, _v, launch);
            const i = at + c * 6;
            const s = _grid;
            out[i] = s.point.x + s.up.x * band * k + s.chordDir.x * 0.5 * s.chord + _v.x * age;
            out[i + 1] = s.point.y + s.up.y * band * k + s.chordDir.y * 0.5 * s.chord + _v.y * age - 0.5 * G * age * age;
            out[i + 2] = s.point.z + s.up.z * band * k + s.chordDir.z * 0.5 * s.chord + _v.z * age;
            out[i + 3] = _v.x;
            out[i + 4] = _v.y - G * age;
            out[i + 5] = _v.z;
        }
    }
    return true;
}

export function sheetPointAt(history: EmissionHistory, now: number, k: number, age: number, side: number, boost: number, out: Vector3, vel?: Vector3): Vector3 | null {
    const s = history.sample(now - age);
    if (!s) return null;
    const band = bandHeight(s);
    if (band <= 0) return null;
    const v = launchVelocity(s, k, side, boost, vel ?? new Vector3());
    out.copy(s.point).addScaledVector(s.up, band * k).addScaledVector(s.chordDir, 0.5 * s.chord)
        .addScaledVector(v, age).addScaledVector(GRAVITY, 0.5 * age * age);
    v.addScaledVector(GRAVITY, age);
    return out;
}


