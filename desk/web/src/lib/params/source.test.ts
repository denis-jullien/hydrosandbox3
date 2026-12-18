import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get, writable } from 'svelte/store';
import type { ParamRow, ParamValue } from './row';
import type { Reported } from './reported';
import { trackSource, type ParamSource } from './source';
import { CONFIRM_TIMEOUT_MS } from './tracking';

const row = (name: string, value: ParamValue, extra: Partial<ParamRow> = {}): ParamRow => ({
    name, label: name, unit: '', group: '', kind: 'float', value, readOnly: false, description: '', ...extra,
});

let seq = 0;
/** One bridge event reporting these values (each numbered, as reportedParams does). */
const rep = (entries: [string, ParamValue][], base: ReadonlyMap<string, Reported> = new Map()): ReadonlyMap<string, Reported> =>
    new Map([...base, ...entries.map(([k, value]) => [k, { value, seq: ++seq }] as [string, Reported])]);

function setup() {
    const rows = writable<ParamRow[]>([row('/n.a', 1.0, { step: 0.01 })]);
    const reported = writable<ReadonlyMap<string, Reported>>(rep([['/n.a', 1.0]]));
    const connection = writable({ connected: true });
    const writes: [string, ParamValue][] = [];
    const source: ParamSource = {
        id: 'n', title: 'N', rows,
        set: (name, value) => {
            writes.push([name, value]);
            rows.update((list) => list.map((r) => (r.name === name ? { ...r, value } : r)));   // optimistic, as the sources
        },
    };
    const tracked = trackSource(source, { reported, connection, tickMs: 50 });
    const off = tracked.rows.subscribe(() => {});
    const at = (name: string) => get(tracked.rows).find((r) => r.name === name)!;
    return { rows, reported, connection, writes, tracked, off, at };
}

describe('a tracked parameter source', () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it('pending shows the written value; the node reporting it confirms', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.2);
        expect(t.at('/n.a')).toMatchObject({ shown: 1.2, write: { status: 'pending' } });
        t.reported.set(rep([['/n.a', 1.2]]));
        expect(t.at('/n.a')).toMatchObject({ shown: 1.2, write: { status: 'confirmed' } });
        expect(t.writes).toEqual([['/n.a', 1.2]]);
        t.off();
    });

    it('a node that clamps the value: flagged, the node\'s value shown (never the refused one)', () => {
        const t = setup();
        t.tracked.set('/n.a', 9);
        t.reported.set(rep([['/n.a', 4]]));
        expect(t.at('/n.a')).toMatchObject({ shown: 4, write: { status: 'flagged' } });
        t.off();
    });

    it('a stale reply keeps it pending; no reply within CONFIRM_TIMEOUT_MS: unconfirmed', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.5);
        t.reported.set(rep([['/other', 1]], get(t.reported)));   // another parameter's report: nothing for /n.a
        expect(t.at('/n.a').write.status).toBe('pending');
        vi.advanceTimersByTime(CONFIRM_TIMEOUT_MS + 100);
        expect(t.at('/n.a').write.status).toBe('unconfirmed');
        t.off();
    });

    it('a reconnection forgets the write states', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.5);
        t.connection.set({ connected: false });
        t.rows.set([]);
        t.reported.set(new Map());
        t.connection.set({ connected: true });
        t.rows.set([row('/n.a', 1.0, { step: 0.01 })]);
        expect(t.at('/n.a')).toMatchObject({ shown: 1.0, write: { status: 'idle' } });
        t.off();
    });

    it('back to the value from before a quick burst (+ then −): the node re-reporting that same value confirms', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.1);
        t.tracked.set('/n.a', 1.0);
        t.reported.set(rep([['/n.a', 1.0]]));   // the re-list after the burst: unchanged
        expect(t.at('/n.a').write.status).toBe('confirmed');
        t.off();
    });

    it('a write from outside the card (manual input ramping a setpoint): shown is the source\'s value, not a stale report', () => {
        const t = setup();
        t.reported.set(rep([['/n.a', 3]]));
        t.rows.set([row('/n.a', 8, { step: 0.01 })]);   // the node store's optimistic value, the re-list not yet in
        expect(t.at('/n.a').shown).toBe(8);
        t.off();
    });
});

