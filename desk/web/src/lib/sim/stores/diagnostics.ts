// The statuses of `/diagnostics` (diagnostic_msgs/DiagnosticArray) by status name: the plant
// (`hs_plant: ...`), the scene node (`hs_scene`: ERROR when the mesh ids differ) and the stand-in
// each send only their own statuses, so a status is kept until a new message names it again.
import { readable, type Readable } from 'svelte/store';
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

export const diagnostics: Readable<DiagnosticRow[]> = readable<DiagnosticRow[]>([], (set) => {
    const rows = new Map<string, DiagnosticRow>();
    return watchTopics((topic) => topic === DIAGNOSTICS_TOPIC,
        (_topic, m: { header: { stamp: { sec: number; nanosec: number } }; status: StatusMsg[] }) => {
            const time = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9;
            for (const s of m.status) {
                rows.set(s.name, {
                    name: s.name, level: Number(s.level), message: s.message, hardwareId: s.hardware_id,
                    values: s.values.map(({ key, value }) => ({ key, value })), time,
                });
            }
            set([...rows.values()].sort(byLevel));
        });
});
