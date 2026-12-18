// The statuses of `/diagnostics` (diagnostic_msgs/DiagnosticArray), by node. Each message of a node
// holds ALL the statuses of that node of now (a snapshot): the plant sends one status per health kind
// present, its notes and its timing (hs_plant/convert.py `diagnostics_of`), and omits a kind that has
// cleared; the scene node (scene_node.py `_publish_diagnostics`) and the stand-in
// (standin_node.py) send their one status. A node is its `hardware_id` ("hs_plant", "hs_scene",
// "hs_m7_standin"). So each message replaces all the rows of its node. A node not heard for
// STALE_AFTER_MS shows its rows as STALE (grey), not with their last level. A disconnect clears all.
// A node that never sent (a plant that did not start) has no row, so it is never STALE.
// The watch runs from the load of the page, not only while the pane is open (ruling R-T11b: an ERROR
// must be seen with the pane closed; each node sends about 1 message per s).
import { derived, readable, type Readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import { rosConnection } from '$lib/stores/ros-connection';

export const DIAGNOSTICS_TOPIC = '/diagnostics';
/** The levels of DiagnosticStatus (OK=0, WARN=1, ERROR=2, STALE=3). */
export const LEVELS = ['OK', 'WARN', 'ERROR', 'STALE'] as const;

/** A node not heard for this long (ms of wall time) is STALE (no source; the plant repeats each 1 s:
 *  hs_plant/diagnostics.py DIAGNOSTICS_PERIOD_NS). */
export const STALE_AFTER_MS = 3000;
const STALE = 3;

export interface DiagnosticRow {
    name: string;
    /** The level shown: as sent, or STALE (3) when the node is stale. */
    level: number;
    /** The level as sent. */
    sentLevel: number;
    message: string;
    hardwareId: string;
    values: { key: string; value: string }[];
    /** The header stamp of the message that gave it (s). */
    time: number;
}

export const levelName = (level: number): string => LEVELS[level] ?? String(level);

/** ERROR first, then WARN, STALE, OK; by name in a level (an order for the eye: no source). */
const RANK: Record<number, number> = { 2: 0, 1: 1, 3: 2, 0: 3 };
export const byLevel = (a: DiagnosticRow, b: DiagnosticRow): number =>
    (RANK[a.level] ?? -1) - (RANK[b.level] ?? -1) || a.name.localeCompare(b.name);

interface StatusMsg { level: number; name: string; message: string; hardware_id: string; values: { key: string; value: string }[] }

function createDiagnostics(): Readable<DiagnosticRow[]> {
    let current: DiagnosticRow[] = [];
    const listeners = new Set<(rows: DiagnosticRow[]) => void>();
    /** The rows of each node (hardware_id) and the wall time (ms) of its last message. */
    /** `staleRows`: the STALE copy of `rows`, made one time, so that a publish for another node does
     *  not give new objects (and a new value of the store) for this node. */
    const nodes = new Map<string, {
        received: number; rows: DiagnosticRow[]; staleRows?: DiagnosticRow[]; timer: ReturnType<typeof setTimeout>;
    }>();

    function publish() {
        const now = Date.now();
        const next: DiagnosticRow[] = [];
        for (const node of nodes.values()) {
            if (now - node.received > STALE_AFTER_MS) {
                node.staleRows ??= node.rows.map((row) => ({ ...row, level: STALE }));
                next.push(...node.staleRows);
            } else {
                next.push(...node.rows);
            }
        }
        next.sort(byLevel);
        const same = next.length === current.length && next.every((r, i) => r === current[i]);
        if (same) return;
        current = next;
        listeners.forEach((l) => l(current));
    }

    watchTopics((topic) => topic === DIAGNOSTICS_TOPIC,
        (_topic, m: { header: { stamp: { sec: number; nanosec: number } }; status: StatusMsg[] }) => {
            const time = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9;
            const received = Date.now();
            const byNode = new Map<string, DiagnosticRow[]>();
            for (const s of m.status) {
                const node = s.hardware_id || s.name;
                const level = Number(s.level);
                const row: DiagnosticRow = {
                    name: s.name, level, sentLevel: level, message: s.message, hardwareId: s.hardware_id,
                    values: s.values.map(({ key, value }) => ({ key, value })), time,
                };
                (byNode.get(node) ?? byNode.set(node, []).get(node)!).push(row);
            }
            for (const [node, rows] of byNode) {
                clearTimeout(nodes.get(node)?.timer);
                // a node that sends no more message turns STALE just after STALE_AFTER_MS
                nodes.set(node, { received, rows, timer: setTimeout(publish, STALE_AFTER_MS + 1) });
            }
            publish();
        });
    rosConnection.subscribe((state) => {
        if (state.connected || nodes.size === 0) return;
        for (const node of nodes.values()) clearTimeout(node.timer);
        nodes.clear();
        publish();
    });

    return readable(current, (set) => {
        set(current);
        listeners.add(set);
        return () => { listeners.delete(set); };
    });
}

export const diagnostics = createDiagnostics();

/** The count of ERROR, STALE and WARN statuses of now (a dead plant turns STALE: it must be seen). */
export const diagnosticsAlarm: Readable<{ errors: number; stale: number; warnings: number }> = derived(diagnostics, (rows) => ({
    errors: rows.filter((r) => r.level === 2).length,
    stale: rows.filter((r) => r.level === STALE).length,
    warnings: rows.filter((r) => r.level === 1).length,
}));
