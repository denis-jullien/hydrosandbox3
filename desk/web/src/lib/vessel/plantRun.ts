// The latest `/fcs/plant/run` (hs_interfaces/PlantRun: reliable, depth 1, transient local; sent at the
// start of the plant, after each reset and after each change of the pause). The page reads the step
// (the row rate of the plots) and the beam of each radar (the range cones).
import { readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export const PLANT_RUN_TOPIC = '/fcs/plant/run';

/** The fields of PlantRun that the page reads (the names of the message). */
export interface PlantRunMsg {
    craft_name: string;
    dt_s: number;
    epoch: number;
    paused: boolean;
    radar_names: string[];
    radar_half_angle_rad: ArrayLike<number>;
}

export const plantRun = readable<PlantRunMsg | null>(null, (set) =>
    watchTopics((topic) => topic === PLANT_RUN_TOPIC, (_topic, m: PlantRunMsg) => {
        set({
            craft_name: m.craft_name, dt_s: m.dt_s, epoch: m.epoch, paused: m.paused,
            radar_names: [...m.radar_names], radar_half_angle_rad: Array.from(m.radar_half_angle_rad),
        });
    }));
