// Latest `/fcs/vn300` (fcs_interfaces/Vn300: body FSD sensor axes, NED world, quaternion
// body → NED as x, y, z, w).

import { readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export interface Vn300 {
    quaternion: { x: number; y: number; z: number; w: number };
    omega: number[];
    velNed: number[];
    velBody: number[];
    accelBody: number[];
    insStatus: number;
}

export const vn300 = readable<Vn300 | null>(null, (set) =>
    watchTopics((topic) => topic === '/fcs/vn300', (_topic, m) => {
        const [x, y, z, w] = Array.from(m.quaternion_xyzw as ArrayLike<number>);
        set({
            quaternion: { x, y, z, w },
            omega: Array.from(m.omega_rad),
            velNed: Array.from(m.vel_ned_ms),
            velBody: Array.from(m.vel_body_ms),
            accelBody: Array.from(m.linear_accel_body_ms2),
            insStatus: m.ins_status,
        });
    }));
