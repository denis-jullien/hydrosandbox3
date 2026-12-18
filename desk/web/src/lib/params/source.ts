// A parameter source (params/adapters) with the node's side added: each write's confirmation (params/
// tracking, from the values the bridge reports). The control shows the written value while pending,
// the node's last report when it refused the write or did not answer, else the source's value — never
// an optimistic value the node refused.
import { get, readable, writable, type Readable } from 'svelte/store';
import type { ParamRow, ParamValue } from './row';
import type { Reported } from './reported';
import { IDLE, onReport, onTick, onWrite, type WriteState } from './tracking';

export interface ParamSource {
    id: string;
    title: string;
    rows: Readable<ParamRow[]>;
    set(name: string, value: ParamValue): void;
}

export interface TrackedRow extends ParamRow {
    write: WriteState;
    shown: ParamValue;
}

export interface TrackedSource {
    id: string;
    title: string;
    rows: Readable<TrackedRow[]>;
    set(name: string, value: ParamValue): void;
}

export interface TrackDeps {
    reported: Readable<ReadonlyMap<string, Reported>>;
    connection: Readable<{ connected: boolean }>;
    now?: () => number;
    tickMs?: number;
}

export function trackSource(source: ParamSource, deps: TrackDeps): TrackedSource {
    const now = deps.now ?? (() => Date.now());
    const writes = writable(new Map<string, WriteState>());
    let latestRows: ParamRow[] = [];
    let latestReported: ReadonlyMap<string, Reported> = new Map();
    const seenSeq = new Map<string, number>();
    const stepOf = (name: string) => latestRows.find((r) => r.name === name)?.step ?? 0;

    const rows = readable<TrackedRow[]>([], (set) => {
        let ticker: ReturnType<typeof setInterval> | null = null;
        const publish = () => {
            const w = get(writes);
            set(latestRows.map((r) => {
                const write = w.get(r.name) ?? IDLE;
                const node = latestReported.get(r.name)?.value;
                // The written value while pending; the node's when it refused or did not answer; else the
                // source's (it follows writes from outside the card too: manual input's setpoints).
                const shown = write.status === 'pending' && write.written !== undefined ? write.written
                    : write.status === 'flagged' || write.status === 'unconfirmed' ? node ?? r.value
                    : r.value;
                return { ...r, write, shown };
            }));
            const pending = [...w.values()].some((s) => s.status === 'pending');
            if (pending && ticker === null) {
                ticker = setInterval(() => writes.update((m) => new Map([...m].map(([k, s]) => [k, onTick(s, now(), undefined, stepOf(k))]))), deps.tickMs ?? 250);
            } else if (!pending && ticker !== null) {
                clearInterval(ticker);
                ticker = null;
            }
        };
        const offConnection = deps.connection.subscribe((c) => {
            if (!c.connected) writes.set(new Map());
        });
        const offRows = source.rows.subscribe((r) => {
            latestRows = r;
            publish();
        });
        const offReported = deps.reported.subscribe((rep) => {
            latestReported = rep;
            // Each report once (by its number): an unchanged value reported again still counts.
            writes.update((m) => new Map([...m].map(([k, s]) => {
                const r = rep.get(k);
                if (!r || r.seq <= (seenSeq.get(k) ?? 0)) return [k, s];
                seenSeq.set(k, r.seq);
                return [k, onReport(s, r.value, stepOf(k))];
            })));
        });
        const offWrites = writes.subscribe(publish);
        return () => {
            offRows();
            offReported();
            offWrites();
            offConnection();
            if (ticker !== null) clearInterval(ticker);
        };
    });

    function set(name: string, value: ParamValue): void {
        const before = latestReported.get(name)?.value ?? latestRows.find((r) => r.name === name)?.value;
        const r = latestReported.get(name);
        if (r) seenSeq.set(name, r.seq);            // reports before this write settle nothing
        writes.update((m) => new Map(m).set(name, onWrite(m.get(name) ?? IDLE, value, before, now())));
        source.set(name, value);
    }
    return { id: source.id, title: source.title, rows, set };
}
