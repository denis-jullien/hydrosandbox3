// The dashboard's fields: a series key with '*' stands for every field it matches (the defaults name
// no vessel's actuators, sensors or wings; the fields are whatever the topics carry), and only the
// fields in use keep a history.
import type { GraphConfigState, SeriesConfig } from '$lib/types';
import type { SchemaFields } from './schemaFields';

const patterns = new Map<string, RegExp>();
function patternOf(key: string): RegExp {
    let re = patterns.get(key);
    if (!re) {
        const body = key.split('*').map((part) => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('(.+)');
        re = new RegExp(`^${body}$`);
        patterns.set(key, re);
    }
    return re;
}

/** The series a plot shows: plain keys as they are, each pattern as one series per matching field,
 *  labelled by what '*' matched (a band pattern pairs each field with its own); a field once. */
export function expandSeries(series: SeriesConfig[], fields: string[]): SeriesConfig[] {
    const out: SeriesConfig[] = [];
    const seen = new Set<string>();
    const push = (s: SeriesConfig) => {
        if (seen.has(s.key)) return;
        seen.add(s.key);
        out.push(s);
    };
    for (const s of series) {
        if (!s.key.includes('*')) {
            push(s);
            continue;
        }
        const re = patternOf(s.key);
        for (const field of fields) {
            const m = re.exec(field);
            if (!m) continue;
            const parts = m.slice(1);
            let i = 0;
            const bandWith = s.bandWith?.includes('*') ? s.bandWith.replace(/\*/g, () => parts[i++] ?? '') : s.bandWith;
            push({ ...s, key: field, label: `${s.label} ${parts.join(' ')}`, ...(s.bandWith !== undefined ? { bandWith } : {}) });
        }
    }
    return out;
}

/** The field a stat card shows: its key, or the first field that its pattern matches ('' for none). */
export function statField(key: string, fields: readonly string[]): string {
    if (!key.includes('*')) return key;
    const re = patternOf(key);
    // A pattern that ends '_status' (the default, and a user pattern that ends so) names the status of a VN-300
    // sample only: the topic of the field has the VN-300 register '<prefix>_ins_status' too (a radar has no such
    // field; the register itself has no sibling).
    const vn300Only = key.endsWith('_status');
    return fields.find((f) => re.test(f) && (!vn300Only || fields.includes(f.replace(/status$/, 'ins_status')))) ?? '';
}

/** The fields that keep a history: every plotted series (patterns expanded) and every stat card's. */
export function usedFields(config: Pick<GraphConfigState, 'plots' | 'stats'>, fields: string[]): Set<string> {
    const used = new Set<string>();
    for (const plot of config.plots) for (const s of expandSeries(plot.series, fields)) used.add(s.key);
    for (const key of Object.values(config.stats)) {
        const field = statField(key, fields);
        if (field) used.add(field);
    }
    return used;
}

/** The keys and patterns that the setup uses, as written (a pattern not expanded: the fields of a topic
 *  not subscribed are not all known): each series, each band, each stat card. */
export function wantedKeys(config: Pick<GraphConfigState, 'plots' | 'stats'>): string[] {
    const keys = new Set<string>();
    for (const plot of config.plots) {
        for (const s of plot.series) {
            keys.add(s.key);
            if (s.bandWith) keys.add(s.bandWith);
        }
    }
    for (const key of Object.values(config.stats)) if (key) keys.add(key);
    return [...keys];
}

/** Whether a key or a pattern can name a field of a topic with these schema fields: a field of the
 *  list, or a name under the head of one of its arrays that only the messages give. */
export function topicWanted(schema: Pick<SchemaFields, 'fields' | 'lists'>, keys: readonly string[]): boolean {
    for (const key of keys) {
        if (!key.includes('*')) {
            if (schema.fields.has(key) || schema.lists.some((head) => key.startsWith(head))) return true;
            continue;
        }
        const re = patternOf(key);
        for (const field of schema.fields.keys()) if (re.test(field)) return true;
        const literal = key.slice(0, key.indexOf('*'));
        if (schema.lists.some((head) => literal.startsWith(head) || head.startsWith(literal))) return true;
    }
    return false;
}

/** Unit tokens in a field name (the contract's names carry them: distances_m, vel_body_ms). */
const UNIT_TOKENS: Record<string, string> = { m: 'm', rad: 'rad', deg: 'deg', ms: 'm/s', ms2: 'm/s²', rads: 'rad/s', revps: 'rev/s', nm: 'N·m', n: 'N' };
/** Else the standard ROS message field names. */
const FIELD_UNITS: Array<[RegExp, string]> = [
    [/_force_[xyz]$/, 'N'],
    [/_torque_[xyz]$/, 'Nm'],
    [/_linear_[xyz]$/, 'm/s'],
    [/_angular_[xyz]$/, 'rad/s'],
    [/_(translation|position)_[xyz]$/, 'm'],
    [/_range$/, 'm'],
    [/(^|_)position_/, 'rad'], // JointState: position_<joint>
    [/(^|_)velocity_/, 'rad/s'],
];

/** A new series' units, guessed from its field name ('' when nothing tells). */
export function guessUnits(key: string): string {
    if (/_(roll|pitch|yaw)$/.test(key)) return 'deg';
    const tokens = key.split('_');
    for (let i = tokens.length - 1; i >= 0; i--) {
        const unit = UNIT_TOKENS[tokens[i]];
        if (unit) return unit;
    }
    return FIELD_UNITS.find(([re]) => re.test(key))?.[1] ?? '';
}
