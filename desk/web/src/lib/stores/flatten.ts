// Any decoded ROS message as flat numeric fields: the dashboard knows no message type in advance.
import { quaternionToEuler } from '$lib/types';

/** A message with a longer array gives no fields (flattenMessage → null: its topic is dropped): an
 *  image, a point cloud, a map — not telemetry, and not worth its bandwidth. */
export const MAX_ARRAY = 64;
/** A message giving more fields than this gives none (flattenMessage → null: its topic is dropped). */
export const MAX_FIELDS = 512;

const safe = (s: string): string => s.replace(/[^A-Za-z0-9_]/g, '_');

/** The name `flattenMessage` gives the value at `segments` (keys, element names or indices) of a
 *  message under `prefix`: what a plot's series is keyed by. */
export const fieldName = (prefix: string, ...segments: string[]): string => [prefix, ...segments.map(safe)].join('_');

/** A topic's field prefix: its path without the leading '/', as a safe identifier ("/fcs/pose" → "fcs_pose"). */
export const topicPrefix = (topic: string): string => safe(topic.replace(/^\/+/, ''));

type Leaf = number | bigint | boolean;
/** Where a field sits in its message: its path's names (as the message names them), what the last one
 *  is — an object's key, an array element's name or index, or a roll / pitch / yaw derived from an
 *  orientation — and which segments are array elements' names or indices (a TF frame). */
export interface FieldPath { segments: string[]; last: 'key' | 'element' | 'euler'; elements?: number[] }
const isLeaf = (v: unknown): v is Leaf => typeof v === 'number' || typeof v === 'bigint' || typeof v === 'boolean';
const toNumber = (v: Leaf): number => (typeof v === 'boolean' ? (v ? 1 : 0) : Number(v));
const isArrayLike = (v: unknown): v is ArrayLike<unknown> =>
    Array.isArray(v) || (ArrayBuffer.isView(v) && !(v instanceof DataView));
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !isArrayLike(v);
const isQuaternion = (o: Record<string, unknown>): boolean =>
    ['x', 'y', 'z', 'w'].every((k) => typeof o[k] === 'number') && Object.keys(o).length === 4;
/** A quaternion as an array, its order in its name (Vn300's quaternion_xyzw). */
const isXyzwArray = (key: string, v: ArrayLike<unknown>): boolean => key.endsWith('xyzw') && v.length === 4;

/** Names for n array elements, or null (then indexed): unique, non-empty strings. */
function uniqueNames(names: unknown[]): string[] | null {
    if (!names.every((s) => typeof s === 'string' && s !== '')) return null;
    return new Set(names).size === names.length ? (names as string[]) : null;
}

/** The names of a numeric array's n elements: the nearest array of n unique strings declared before
 *  it (JointState's name; PlantSample's actuator_names before actuator_positions_rad, rangefinder_names
 *  before rangefinder_distances_m, of the same length or not). */
function precedingNames(parent: Record<string, unknown>, key: string, n: number): string[] | null {
    const entries = Object.entries(parent);
    for (let i = entries.findIndex(([k]) => k === key) - 1; i >= 0; i--) {
        const v = entries[i][1];
        if (Array.isArray(v) && v.length === n && typeof v[0] === 'string') {
            const names = uniqueNames(v);
            if (names) return names;
        }
    }
    return null;
}

/** Each message's first string field, if every element has one and they are unique (TF's child_frame_id). */
function elementNames(elements: ArrayLike<unknown>): string[] | null {
    const names = Array.from(elements, (e) =>
        isObject(e) ? Object.entries(e).find(([k, v]) => k !== 'header' && typeof v === 'string')?.[1] : undefined);
    return uniqueNames(names);
}

/** Every number and boolean of a decoded message as `${prefix}_${path}` (the header and strings left
 *  out; an orientation also as roll / pitch / yaw in degrees), or null for a message that is not
 *  telemetry (an array longer than MAX_ARRAY, more than MAX_FIELDS fields). Each field's path goes into
 *  `paths` when given. */
export function flattenMessage(prefix: string, msg: unknown, paths?: Map<string, FieldPath>): Record<string, number> | null {
    const out: Record<string, number> = {};
    let count = 0;
    const put = (key: string, v: number, segments: string[], last: FieldPath['last'], elements: number[]): boolean => {
        out[key] = v;
        paths?.set(key, { segments, last, elements });
        return ++count <= MAX_FIELDS;
    };

    const euler = (path: string, segments: string[], elements: number[], q: { x: number; y: number; z: number; w: number }): boolean => {
        const e = quaternionToEuler(q);
        return put(`${path}_roll`, e.roll, [...segments, 'roll'], 'euler', elements)
            && put(`${path}_pitch`, e.pitch, [...segments, 'pitch'], 'euler', elements)
            && put(`${path}_yaw`, e.yaw, [...segments, 'yaw'], 'euler', elements);
    };

    // key: v's field name in parent (null for array elements and the message itself); last: what v is to its parent.
    const visit = (path: string, segments: string[], elements: number[], v: unknown, parent: Record<string, unknown> | null, key: string | null, last: FieldPath['last']): boolean => {
        if (isLeaf(v)) return put(path, toNumber(v), segments, last, elements);
        if (isArrayLike(v)) {
            if (v.length > MAX_ARRAY) return false;
            if (v.length === 0) return true;
            const first = v[0];
            if (isLeaf(first)) {
                const names = parent && key !== null ? precedingNames(parent, key, v.length) : null;
                for (let i = 0; i < v.length; i++) {
                    const name = names ? names[i] : String(i);
                    if (!put(`${path}_${safe(name)}`, toNumber(v[i] as Leaf), [...segments, name], 'element', [...elements, segments.length])) return false;
                }
                if (key !== null && isXyzwArray(key, v)) {
                    const [x, y, z, w] = Array.from(v as ArrayLike<Leaf>, toNumber);
                    return euler(path, segments, elements, { x, y, z, w });
                }
                return true;
            }
            if (isObject(first)) {
                const names = elementNames(v);
                for (let i = 0; i < v.length; i++) {
                    const name = names ? names[i] : String(i);
                    if (!visit(`${path}_${safe(name)}`, [...segments, name], [...elements, segments.length], v[i], null, null, 'element')) return false;
                }
            }
            return true;
        }
        if (isObject(v)) {
            for (const [k, child] of Object.entries(v)) {
                if (k === 'header') continue;
                if (!visit(`${path}_${safe(k)}`, [...segments, k], elements, child, v, k, 'key')) return false;
            }
            if (isQuaternion(v)) return euler(path, segments, elements, v as { x: number; y: number; z: number; w: number });
        }
        return true;
    };

    return visit(prefix, [], [], msg, null, null, 'key') ? out : null;
}
