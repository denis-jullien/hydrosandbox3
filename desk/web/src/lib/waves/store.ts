// The sea of the plant, from the latched /fcs/plant/sea; CALM until the plant publishes it.
import { writable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import { CALM, seaFromMessage, type PlantSeaMsg, type SeaData } from './sea';

export const PLANT_SEA_TOPIC = '/fcs/plant/sea';

const store = writable<SeaData>(CALM);
export const sea = { subscribe: store.subscribe };

export function startSea(): () => void {
    return watchTopics((topic) => topic === PLANT_SEA_TOPIC, (_topic, message: PlantSeaMsg) => {
        try { store.set(seaFromMessage(message)); } catch (e) { console.warn(`[sea] bad ${PLANT_SEA_TOPIC}:`, e); }
    });
}
