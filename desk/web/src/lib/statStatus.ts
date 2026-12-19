// The INS card shows the status of the HS sample (hydrosandbox.sensors Status, element.py), by name.
// The colours have no source: green for a good value, amber for a weak one, red for no value.
const STATUS: Record<number, { text: string; color: string }> = {
    0: { text: 'MEASURED', color: 'text-emerald-600' },
    1: { text: 'COASTING', color: 'text-amber-600' },
    2: { text: 'ACQUIRING', color: 'text-amber-600' },
    3: { text: 'OK', color: 'text-emerald-600' },
    4: { text: 'INVALID', color: 'text-red-600' },
};
const NEUTRAL = 'text-slate-500';

/** The text and the colour class of a status value. An unknown value shows its number; no value: no text. */
export function statStatusLook(value: number | undefined): { text: string | undefined; color: string } {
    if (value === undefined) return { text: undefined, color: NEUTRAL };
    return STATUS[value] ?? { text: String(value), color: NEUTRAL };
}
