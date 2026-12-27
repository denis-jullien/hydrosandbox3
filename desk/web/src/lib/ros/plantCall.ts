// One service of the HS plant over the bridge: available only while the bridge advertises it (the
// boat has none), one call at a time, a timeout, and its reply (success, message) shown for a moment.
import { writable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';

/** How long the outcome stays shown before the button returns to idle. */
export const RESULT_SHOWN_MS = 3000;

export type CallPhase = 'idle' | 'pending' | 'done' | 'failed';
export interface PlantCallState { available: boolean; phase: CallPhase; message: string }

/** A call of `service`; one unanswered for `timeoutMs` fails (callService itself never times out). */
export function createPlantCall(service: string, timeoutMs: number) {
    const state = writable<PlantCallState>({ available: false, phase: 'idle', message: '' });
    let offs: Array<() => void> = [];
    let pending = false;
    let shown: ReturnType<typeof setTimeout> | undefined;

    const refresh = () => {
        const available = [...rosConnection.getServices().values()].some((s) => s.name === service);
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

    /** Call the service with `request` (ignored while a call is pending). */
    async function call(request: Record<string, unknown>): Promise<void> {
        if (pending) return;
        pending = true;
        clearTimeout(shown);
        state.update((s) => ({ ...s, phase: 'pending', message: '' }));
        let timer: ReturnType<typeof setTimeout> | undefined;
        const timeout = new Promise<never>((_, reject) => {
            timer = setTimeout(() => reject(new Error('no reply')), timeoutMs);
        });
        try {
            const reply = await Promise.race([rosConnection.callService<{ success: boolean; message: string }>(service, request), timeout]);
            settle(reply.success ? 'done' : 'failed', reply.message ?? '');
        } catch (e) {
            settle('failed', e instanceof Error ? e.message : String(e));
        } finally {
            clearTimeout(timer);
        }
    }

    return { subscribe: state.subscribe, call };
}
