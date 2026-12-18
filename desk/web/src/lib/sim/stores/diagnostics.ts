// The statuses of `/diagnostics` (diagnostic_msgs/DiagnosticArray) by status name: the plant
// (`hs_plant: ...`), the scene node (`hs_scene`: ERROR when the mesh ids differ) and the stand-in
// each send only their own statuses, so a status is kept until a new message names it again.
// The watch runs from the load of the page, not only while the pane is open (ruling R-T11b: an ERROR
// must be seen with the pane closed; each node sends about 1 message per s).
import { derived, readable, type Readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export const DIAGNOSTICS_TOPIC = '/diagnostics';
/** The levels of DiagnosticStatus (OK=0, WARN=1, ERROR=2, STALE=3). */
export const LEVELS = ['OK', 'WARN', 'ERROR', 'STALE'] as const;

export interface DiagnosticRow {
    name: string;
    level: number;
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
    const rows = new Map<string, DiagnosticRow>();
    watchTopics((topic) => topic === DIAGNOSTICS_TOPIC,
        (_topic, m: { header: { stamp: { sec: number; nanosec: number } }; status: StatusMsg[] }) => {
            const time = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9;
            for (const s of m.status) {
                rows.set(s.name, {
                    name: s.name, level: Number(s.level), message: s.message, hardwareId: s.hardware_id,
                    values: s.values.map(({ key, value }) => ({ key, value })), time,
                });
            }
            current = [...rows.values()].sort(byLevel);
            listeners.forEach((l) => l(current));
        });
    return readable(current, (set) => {
        set(current);
        listeners.add(set);
        return () => { listeners.delete(set); };
    });
}

export const diagnostics = createDiagnostics();

/** The highest level of now: the count of ERROR and of WARN statuses. */
export const diagnosticsAlarm: Readable<{ errors: number; warnings: number }> = derived(diagnostics, (rows) => ({
    errors: rows.filter((r) => r.level === 2).length,
    warnings: rows.filter((r) => r.level === 1).length,
}));
