// The start of air of a user (/fcs/plant/start_air) and the reason, as text, why no air is there: the
// reply of a refusal, or the note of the plant that the air ended in its own step (`_AIR_NOT_KEPT` of
// hs_plant/plant_node.py; it is one time on /diagnostics). A success of the service is not that air
// stays: only /fcs/plant/ventilation shows the air.
import { get, writable, type Readable } from 'svelte/store';
import { createPlantCall } from '$lib/ros/plantCall';
import { rosConnection } from '$lib/stores/ros-connection';
import { diagnostics, type DiagnosticRow } from '$lib/sim/stores/diagnostics';

/** How long a reason stays (ms; no source: time to read one line). */
export const REASON_SHOWN_MS = 10_000;
const NOT_KEPT = 'air did not stay: ';

const plantCall = createPlantCall('/fcs/plant/start_air', 10_000);
const reason = writable('');
let shown: ReturnType<typeof setTimeout> | undefined;
let stopWait = () => {};

function show(text: string) {
    clearTimeout(shown);
    reason.set(text);
    if (text) shown = setTimeout(() => reason.set(''), REASON_SHOWN_MS);
}

/** The notes of the plant of now; none while they are STALE. */
const notesOf = (rows: DiagnosticRow[]) => rows.find((r) => r.name === 'hs_plant: notes' && r.level === r.sentLevel);

/** Show the note of `unit` that comes after now. It has no time limit: a paused plant makes the step later. */
function waitForNote(unit: string) {
    const before = notesOf(get(diagnostics));
    stopWait = diagnostics.subscribe((rows) => {
        const row = notesOf(rows);
        if (!row || row === before) return;
        const note = row.message.split('; ').find((n) => n.startsWith(`${NOT_KEPT}${unit}: `));
        if (!note) return;
        stopWait();
        show(note);
    });
}
rosConnection.subscribe((c) => { if (!c.connected) stopWait(); });

/** The state of the call (plantCall.ts). `start` is ignored while a call waits. */
export const startAir = {
    subscribe: plantCall.subscribe,
    async start(unit: string, side: '' | 'upper' | 'lower'): Promise<void> {
        if (get(plantCall).phase === 'pending') return;
        stopWait();
        show('');
        waitForNote(unit);   // before the call: the note can come before the reply
        await plantCall.call({ unit, side });
        const { phase, message } = get(plantCall);
        if (phase !== 'failed') return;
        stopWait();
        show(message);
    },
};

/** Why the last request gave no air; '' for none. */
export const startAirReason: Readable<string> = { subscribe: reason.subscribe };
