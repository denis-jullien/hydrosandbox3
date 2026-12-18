// The parameter control's arithmetic (ParamControl): bounds only from the parameter (none invented — a default
// −100…100 clamped + on a value of 400 to 100), steps from its declared step, its range or its value.

/** Whether the parameter declares a usable range. */
export const hasRange = (min: number | undefined, max: number | undefined): boolean =>
    min !== undefined && max !== undefined && Number.isFinite(min) && Number.isFinite(max) && max > min;

/** `v` within the declared bounds (each only if declared). */
export function limit(v: number, min: number | undefined, max: number | undefined): number {
    let x = v;
    if (min !== undefined && Number.isFinite(min)) x = Math.max(min, x);
    if (max !== undefined && Number.isFinite(max)) x = Math.min(max, x);
    return x;
}

export interface StepOptions { min?: number; max?: number; step?: number; integer: boolean }

/** The declared step; else 1 for an integer; else a power of ten about a hundredth of the range;
 *  else a tenth of the value's leading power of ten (400 → 10, 0.3 → 0.01; 0.01 for 0). */
export function stepFor(o: StepOptions & { value: number }): number {
    if (o.step !== undefined && o.step > 0) return o.step;
    if (o.integer) return 1;
    if (hasRange(o.min, o.max)) return 10 ** Math.floor(Math.log10((o.max! - o.min!) / 100));
    const v = Math.abs(o.value);
    return v > 0 && Number.isFinite(v) ? 10 ** (Math.floor(Math.log10(v)) - 1) : 0.01;
}

/** `v` rounded to the step's decimals (none for an integer). */
export function roundToStep(v: number, step: number, integer: boolean): number {
    const decimals = integer ? 0 : Math.max(0, -Math.floor(Math.log10(step)));
    return parseFloat(v.toFixed(decimals));
}

/** One − (−1) / + (+1) press from `value`. */
export function nudge(value: number, direction: 1 | -1, o: StepOptions): number {
    const step = stepFor({ ...o, value });
    return roundToStep(limit(value + step * direction, o.min, o.max), step, o.integer);
}

/** A typed value: a decimal comma read as a point (a French or German keypad has no point); null when
 *  it is no number, trailing garbage included (parseFloat read "0,35" as 0 and "0.3abc" as 0.3). */
export function parseTyped(raw: string, integer: boolean): number | null {
    const t = raw.trim();
    if (t === '' || (t.match(/,/g)?.length ?? 0) > 1) return null;
    const n = Number(t.replace(',', '.'));
    if (!Number.isFinite(n)) return null;
    return integer ? Math.round(n) : n;
}

/** A typed value as the parameter takes it: within its declared range, on its declared step (counted
 *  from its minimum), whole for an integer — nothing else rounded (a step guessed from the value
 *  turned 0.004 into 0). */
export function applyTyped(v: number, o: StepOptions): number {
    let x = v;
    if (o.step !== undefined && o.step > 0) {
        const base = o.min !== undefined && Number.isFinite(o.min) ? o.min : 0;
        x = parseFloat((base + Math.round((x - base) / o.step) * o.step).toPrecision(12));
    }
    if (o.integer) x = Math.round(x);
    return limit(x, o.min, o.max);
}
