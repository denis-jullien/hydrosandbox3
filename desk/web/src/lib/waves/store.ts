// The latched /fcs/waves sea, CALM until fcs_waves publishes (or when there is no source).
import { writable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import { CALM, seaFromMessage, type SeaData } from './sea';

const store = writable<SeaData>(CALM);
export const sea = { subscribe: store.subscribe };

export function startSea(): () => void {
    return watchTopics((topic) => topic === '/fcs/waves', (_topic, message) => {
        try { store.set(seaFromMessage(message)); } catch (e) { console.warn('[sea] bad /fcs/waves:', e); }
    });
}
