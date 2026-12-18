// Readable names for the dashboard's fields — the editor's pickers and a new series' label: the topic's
// last segment and the field's last segment(s) ("vn300 · pitch" for fcs_vn300_quaternion_xyzw_pitch),
// from the flattener's own path (a flattened key cannot be split back: /fcs/actuators/command and
// /fcs/actuators_command flatten alike). The raw name stays the tooltip.
import type { FieldPath } from './flatten';

const COMPONENT = /^[xyzw]$/;
const topicName = (topic: string): string => topic.split('/').filter(Boolean).at(-1) ?? topic;

// An array element keeps its array's name, an x / y / z / w its parent's; a derived angle stands alone.
function tailOf(path: FieldPath): string[] {
    const s = path.segments;
    const last = s.at(-1) ?? '';
    const parent = s.at(-2);
    return path.last === 'euler' || parent === undefined ? [last]
        : path.last === 'element' || COMPONENT.test(last) ? [parent, last] : [last];
}

export function fieldLabel(topic: string, path: FieldPath): string {
    return `${topicName(topic)} · ${tailOf(path).join(' ')}`;
}

/** The label with the nearest array element's name before its tail ("tf · base_link translation z" for a
 *  TF frame), or null when the path has none outside the tail. */
function withElement(topic: string, path: FieldPath): string | null {
    const tail = tailOf(path);
    const e = (path.elements ?? []).filter((i) => i < path.segments.length - tail.length).at(-1);
    return e === undefined ? null : `${topicName(topic)} · ${[path.segments[e], ...tail].join(' ')}`;
}

const uses = (labels: Map<string, string>): Map<string, number> => {
    const n = new Map<string, number>();
    for (const l of labels.values()) n.set(l, (n.get(l) ?? 0) + 1);
    return n;
};

/** Every field's label, distinct: fields that would read the same take their nearest array element's name
 *  (a TF frame), and if still alike, their whole path. */
export function distinctLabels(fields: ReadonlyMap<string, { topic: string; path: FieldPath }>): Map<string, string> {
    const short = new Map([...fields].map(([key, f]) => [key, fieldLabel(f.topic, f.path)]));
    const shortUses = uses(short);
    const framed = new Map([...short].map(([key, label]) => {
        const f = fields.get(key)!;
        return [key, shortUses.get(label) === 1 ? label : (withElement(f.topic, f.path) ?? label)];
    }));
    const framedUses = uses(framed);
    return new Map([...framed].map(([key, label]) => {
        if (framedUses.get(label) === 1) return [key, label];
        const f = fields.get(key)!;
        return [key, `${topicName(f.topic)} · ${f.path.segments.join(' ')}`];
    }));
}
