// The air of the plant, from /fcs/plant/ventilation (hs_interfaces/PlantVentilation; near-surface
// and tip ventilation design 5.2): the store, the colour of each strip and the lines of the toolbar.
// A real boat sends no such message: then there is no colour and no line.
import { readable, type Readable } from 'svelte/store';
import { Color } from 'three';
import { watchTopics } from '$lib/ros/topics';
import { rosConnection } from '$lib/stores/ros-connection';
import { STALE_AFTER_MS } from '$lib/sim/stores/diagnostics';
import type { LoadPaint, PaintMode, PaintTarget } from './overlay';

export const VENTILATION_TOPIC = '/fcs/plant/ventilation';

/** The message, with its field names (the .msg file gives each of them). */
export interface Ventilation {
    stamp: { sec: number; nanosec: number };
    epoch: number;
    on: boolean;
    units: string[];
    upper_side: string[];
    lower_side: string[];
    air: number[];
    reach: number[];
    start_ratio: number[];
    stay_ratio: number[];
    path: string[];
    by_user: boolean[];
    air_age_s: number[];
    strip_unit: number[];
}

const UNIT_ARRAYS = ['upper_side', 'lower_side', 'air', 'reach', 'start_ratio', 'stay_ratio', 'path', 'by_user', 'air_age_s'] as const;

/** A copy of a decoded message (its typed arrays can be views on the socket's buffer), or null when
 *  an array of the units does not have one value for each unit. */
function copyOf(m: Ventilation): Ventilation | null {
    if (UNIT_ARRAYS.some((key) => m[key].length !== m.units.length)) return null;
    const arrays = Object.fromEntries(
        [...UNIT_ARRAYS, 'units' as const, 'strip_unit' as const].map((key) => [key, Array.from<unknown>(m[key])]));
    return { stamp: { ...m.stamp }, epoch: m.epoch, on: m.on, ...arrays } as Ventilation;
}

function createVentilation(): Readable<Ventilation | null> {
    let current: Ventilation | null = null;
    let stale: ReturnType<typeof setTimeout> | undefined;
    const listeners = new Set<(v: Ventilation | null) => void>();
    const set = (v: Ventilation | null) => {
        if (v === current) return;
        current = v;
        listeners.forEach((l) => l(v));
    };
    // The watch starts at load: the latched message of a shared subscription comes one time only.
    watchTopics((topic) => topic === VENTILATION_TOPIC, (_topic, message: Ventilation) => {
        const next = copyOf(message);
        if (!next) {
            console.warn(`[ventilation] bad ${VENTILATION_TOPIC}: the arrays do not agree in length`);
            return;
        }
        clearTimeout(stale);
        stale = setTimeout(() => set(null), STALE_AFTER_MS);
        set(next);
    });
    rosConnection.subscribe((state) => {
        if (state.connected) return;
        clearTimeout(stale);
        set(null);
    });
    return readable<Ventilation | null>(current, (setStore) => {
        setStore(current);
        listeners.add(setStore);
        return () => { listeners.delete(setStore); };
    });
}

/** The last message; null before one, after a disconnect and STALE_AFTER_MS after the last one. */
export const ventilation = createVentilation();

/** The paint texture holds linear values (paint.ts): `Color` turns the CSS colour into them. */
const AMBER = new Color('#facc15');
const WHITE = new Color('#f8fafc');

/** One RGBA for each strip; the alpha is the share of the colour over the colour of the part.
 *  Wet: 0. Near (`reach` above 1): amber. Air: white, its share the size of the air; on a near unit
 *  from amber to white by the size of the air. A strip with no unit is wet. */
export function airRgba(v: Ventilation): Uint8Array {
    const colour = new Color();
    const rgba = new Uint8Array(v.strip_unit.length * 4);
    v.strip_unit.forEach((unit, strip) => {
        const air = Math.min(1, Math.abs(v.air[unit] ?? 0));
        const near = v.reach[unit] > 1;
        if (!near && !(air > 0)) return;
        if (near) colour.copy(AMBER).lerp(WHITE, air || 0);
        else colour.copy(WHITE);
        const alpha = near ? 1 : air;
        rgba.set([colour.r, colour.g, colour.b, alpha].map((c) => Math.round(c * 255)), 4 * strip);
    });
    return rgba;
}

/** The lines of the toolbar: one for each unit with air or near air, or that the run has none. First
 *  the air that the user started, then other air, then near air (`warn`: amber). */
export function airLabels(v: Ventilation): { text: string; warn: boolean }[] {
    if (!v.on) return [{ text: 'ventilation off', warn: false }];
    const byUser: string[] = [], other: string[] = [], near: string[] = [];
    v.units.forEach((unit, i) => {
        if (v.air[i] > 0 || v.air[i] < 0) {
            const side = v.air[i] > 0 ? v.upper_side[i] : v.lower_side[i];
            const user = v.by_user[i] ? ', started by user' : '';
            (user ? byUser : other).push(`AIR  ${unit}, ${side} side${user}  ${v.air_age_s[i].toFixed(1)} s`);
        } else if (v.reach[i] > 1) near.push(`NEAR AIR  ${unit} tip`);
    });
    return [...[...byUser, ...other].map((text) => ({ text, warn: false })), ...near.map((text) => ({ text, warn: true }))];
}

/** What the painted meshes show: with the load paint on (`load`, overlay.ts) its colours, also while it
 *  has none; else the air; else the colour of the part. No colours: no upload. */
export function paintPlan(load: LoadPaint | null, v: Ventilation | null, targets: PaintTarget[]):
{ rgba: Uint8Array | null; modes: PaintMode[] } {
    const rgba = load ? load.rgba : v && v.strip_unit.length > 0 ? airRgba(v) : null;
    const count = rgba ? rgba.length / 4 : 0;
    if (load?.signal === 'gamma') return { rgba, modes: targets.map((t) => (t.maxRing < count ? 2 : 0)) };
    return { rgba, modes: targets.map((t) => (t.maxPanel < count ? 1 : 0)) };
}
