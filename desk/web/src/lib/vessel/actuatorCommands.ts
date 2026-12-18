// Latest `/fcs/actuator_commands` (fcs_interfaces/ActuatorCommand: the controller's commands,
// not measured positions — angle per actuator name = URDF joint name in rad, shaft speed per
// propeller name in rev/s).

import { readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export interface ActuatorCommands {
    angles: Map<string, number>;
    shaftSpeeds: Map<string, number>;
}

function zip(names: string[], values: ArrayLike<number>): Map<string, number> {
    const out = new Map<string, number>();
    const n = Math.min(names.length, values.length);
    for (let i = 0; i < n; i++) out.set(names[i], values[i]);
    return out;
}

export const actuatorCommands = readable<ActuatorCommands | null>(null, (set) =>
    watchTopics((topic) => topic === '/fcs/actuator_commands', (_topic, m) => {
        set({
            angles: zip(m.actuator_names, m.angle_commands_rad),
            shaftSpeeds: zip(m.propeller_names, m.shaft_speeds_revps),
        });
    }));
