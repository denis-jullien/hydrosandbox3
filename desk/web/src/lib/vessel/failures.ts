// The failures of the plant: /fcs/plant/failures (hs_interfaces/PlantFailures; failure events design,
// section 5) says what can fail and what has failed; /fcs/plant/fail starts one. A failure stays until
// the reset of the plant. A real boat has none of the two: then there is no chip.
import { readable, type Readable } from 'svelte/store';
import { createPlantCall } from '$lib/ros/plantCall';
import { watchTopics } from '$lib/ros/topics';
import { rosConnection } from '$lib/stores/ros-connection';

export const FAILURES_TOPIC = '/fcs/plant/failures';

interface Message { names: string[]; modes: string[]; active_names: string[]; active_modes: string[] }

export interface Failures {
    /** Each thing and each sensor with its modes, in the order of the plant. */
    can: { name: string; modes: string[] }[];
    /** The failures of now, in the order of their starts. */
    active: { name: string; mode: string }[];
}

function createFailures(): Readable<Failures | null> {
    let current: Failures | null = null;
    const listeners = new Set<(f: Failures | null) => void>();
    const set = (f: Failures | null) => {
        current = f;
        listeners.forEach((l) => l(f));
    };
    // The watch starts at load: the latched message comes one time only. It has no age limit: the
    // plant sends it at a change.
    watchTopics((topic) => topic === FAILURES_TOPIC, (_topic, m: Message) => {
        if (m.names.length !== m.modes.length || m.active_names.length !== m.active_modes.length) {
            console.warn(`[failures] bad ${FAILURES_TOPIC}: the arrays do not agree in length`);
            return;
        }
        set({
            can: m.names.map((name, i) => ({ name, modes: m.modes[i].split(' ') })),
            active: m.active_names.map((name, i) => ({ name, mode: m.active_modes[i] })),
        });
    });
    rosConnection.subscribe((state) => { if (!state.connected) set(null); });
    return readable<Failures | null>(current, (setStore) => {
        setStore(current);
        listeners.add(setStore);
        return () => { listeners.delete(setStore); };
    });
}

/** The last message; null before one and after a disconnect. */
export const failures = createFailures();

const plantCall = createPlantCall('/fcs/plant/fail', 10_000);

/** The state of the call (plantCall.ts). `start` is ignored while a call waits. */
export const fail = {
    subscribe: plantCall.subscribe,
    start: (name: string, mode: string) => plantCall.call({ name, mode }),
};
