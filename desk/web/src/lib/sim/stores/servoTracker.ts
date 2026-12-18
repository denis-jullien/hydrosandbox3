// Joint positions from `/joint_states` (sensor_msgs/JointState, the plant's measured positions by
// thing name, rad), for the Actuators pane and the actuator strip. The vessel does not read them:
// its frames move from the `/tf` frames of the scene node (vessel/tfTracker.ts).

import { writable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';

interface ServoState {
    /** joint name → position, rad. */
    positions: Map<string, number>;
}

function createServoTracker() {
    const { subscribe, set } = writable<ServoState>({ positions: new Map() });
    watchTopics((topic) => topic === '/joint_states', (_topic, message: { name: string[]; position: number[] }) => {
        const positions = new Map<string, number>();
        const n = Math.min(message.name.length, message.position.length);
        for (let i = 0; i < n; i++) positions.set(message.name[i], message.position[i]);
        set({ positions });
    });
    rosConnection.subscribe((state) => {
        if (!state.connected) set({ positions: new Map() });
    });
    return { subscribe };
}

export const servoTracker = createServoTracker();
