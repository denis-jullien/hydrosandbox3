// The dashboard's fields: a series key with '*' stands for every field it matches (the defaults name
// no vessel's actuators, sensors or wings; the fields are whatever the topics carry), and only the
// fields in use keep a history.
import type { GraphConfigState, SeriesConfig } from '$lib/types';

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

/** The fields that keep a history: every plotted series (patterns expanded) and every stat card's. */
export function usedFields(config: Pick<GraphConfigState, 'plots' | 'stats'>, fields: string[]): Set<string> {
    const used = new Set<string>();
    for (const plot of config.plots) for (const s of expandSeries(plot.series, fields)) used.add(s.key);
    for (const key of Object.values(config.stats)) if (key) used.add(key);
    return used;
}

/** Unit tokens in a field name (the contract's names carry them: distances_m, vel_body_ms). */
const UNIT_TOKENS: Record<string, string> = { m: 'm', rad: 'rad', deg: 'deg', ms: 'm/s', ms2: 'm/s²', rads: 'rad/s', revps: 'rev/s' };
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
