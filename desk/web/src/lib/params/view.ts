// Finding parameters: the sidebar's filter, the groups (collapsible, remembered) and each card's
// "more" (free text and read-only rows).
import { writable } from 'svelte/store';
import type { ParamRow } from './row';

export function matchesFilter(row: ParamRow, query: string): boolean {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return [row.label, row.name, row.description, row.group].some((s) => s.toLowerCase().includes(q));
}

/** Editable numbers, booleans and choices (a string with fixed values), and the rest (free text,
 *  read-only) for the card's "more". */
export function splitMore<R extends ParamRow>(rows: R[]): { main: R[]; more: R[] } {
    const main: R[] = [], more: R[] = [];
    for (const r of rows) (r.readOnly || (r.kind === 'string' && !r.options) ? more : main).push(r);
    return { main, more };
}

/** The ungrouped first, then the groups by name (or, not sorted, as the source lists them); rows keep
 *  their order. */
export function groupRows<R extends ParamRow>(rows: R[], { sorted = true } = {}): { group: string; rows: R[] }[] {
    const groups = new Map<string, R[]>();
    for (const r of rows) {
        if (!groups.has(r.group)) groups.set(r.group, []);
        groups.get(r.group)!.push(r);
    }
    const listed = [...groups];
    if (sorted) listed.sort(([a], [b]) => (a === '' ? -1 : b === '' ? 1 : a.localeCompare(b)));
    return listed.map(([group, grouped]) => ({ group, rows: grouped }));
}

export const paramFilter = writable('');

const COLLAPSED_KEY = 'fcs-param-groups';
function loadCollapsed(): Set<string> {
    try {
        return new Set(JSON.parse(localStorage.getItem(COLLAPSED_KEY) ?? '[]') as string[]);
    } catch {
        return new Set();
    }
}

/** Collapsed groups by `${sourceId}/${group}`, remembered in the browser. */
export const collapsedGroups = (() => {
    const store = writable<Set<string>>(typeof localStorage === 'undefined' ? new Set() : loadCollapsed());
    return {
        subscribe: store.subscribe,
        toggle(key: string): void {
            store.update((set) => {
                const next = new Set(set);
                if (next.has(key)) next.delete(key);
                else next.add(key);
                try {
                    localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...next]));
                } catch {
                    // storage unavailable: kept for the session
                }
                return next;
            });
        },
    };
})();
