// The reset of the HS plant (`ros2 service call /fcs/plant/reset std_srvs/srv/Trigger`,
// hs_plant/plant_node.py) over the bridge: available only while the bridge advertises the service
// (the boat has none), one call at a time, its reply (Trigger: success, message: the new epoch)
// shown for a moment.
import { writable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';

export const RESET_SERVICE = '/fcs/plant/reset';
/** A call unanswered this long fails (callService itself never times out). */
export const RESET_TIMEOUT_MS = 10_000;
/** How long the outcome stays shown before the button returns to idle. */
export const RESULT_SHOWN_MS = 3000;

export type ResetPhase = 'idle' | 'pending' | 'done' | 'failed';
export interface SimResetState { available: boolean; phase: ResetPhase; message: string }

function createSimReset() {
    const state = writable<SimResetState>({ available: false, phase: 'idle', message: '' });
    let offs: Array<() => void> = [];
    let pending = false;
    let shown: ReturnType<typeof setTimeout> | undefined;

    const refresh = () => {
        const available = [...rosConnection.getServices().values()].some((s) => s.name === RESET_SERVICE);
        state.update((s) => (s.available === available ? s : { ...s, available }));
    };
    rosConnection.subscribe((c) => {
        offs.forEach((off) => off());
        offs = [];
        if (c.connected) {
            offs.push(rosConnection.on('advertiseServices', refresh), rosConnection.on('unadvertiseServices', refresh));
            refresh();
        } else {
            state.update((s) => ({ ...s, available: false }));
        }
    });

    function settle(phase: 'done' | 'failed', message: string) {
        pending = false;
        state.update((s) => ({ ...s, phase, message }));
        shown = setTimeout(() => state.update((s) => (s.phase === phase ? { ...s, phase: 'idle', message: '' } : s)), RESULT_SHOWN_MS);
    }

    /** Reset the simulator (ignored while a reset is pending). */
    async function reset(): Promise<void> {
        if (pending) return;
        pending = true;
        clearTimeout(shown);
        state.update((s) => ({ ...s, phase: 'pending', message: '' }));
        let timer: ReturnType<typeof setTimeout> | undefined;
        const timeout = new Promise<never>((_, reject) => {
            timer = setTimeout(() => reject(new Error('no reply')), RESET_TIMEOUT_MS);
        });
        try {
            const reply = await Promise.race([rosConnection.callService<{ success: boolean; message: string }>(RESET_SERVICE, {}), timeout]);
            settle(reply.success ? 'done' : 'failed', reply.message ?? '');
        } catch (e) {
            settle('failed', e instanceof Error ? e.message : String(e));
        } finally {
            clearTimeout(timer);
        }
    }

    return { subscribe: state.subscribe, reset };
}

export const simReset = createSimReset();
