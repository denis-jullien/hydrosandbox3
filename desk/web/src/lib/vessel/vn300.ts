// The latest VN-300 sample: `/fcs/sensors/<name>` of type hs_interfaces/Vn300Sample (the plant names
// the topic after the sensor: "imu" in the MiniPOC, "vn300" in the SiFly; the type tells, not the
// name). Case axes FSD, world NED, quaternion body → NED as x, y, z, w (scalar last).

import { readable } from 'svelte/store';
import { messageType, watchTopics } from '$lib/ros/topics';

export const SENSOR_PREFIX = '/fcs/sensors/';
export const VN300_TYPE = 'hs_interfaces/Vn300Sample';

export interface Vn300 {
    quaternion: { x: number; y: number; z: number; w: number };
    omega: number[];
    velNed: number[];
    velBody: number[];
    accelBody: number[];
    insStatus: number;
    /** The code of hydrosandbox.sensors Status and the name of the health kind ('' for none). */
    status: number;
    reason: string;
}

export const vn300 = readable<Vn300 | null>(null, (set) =>
    watchTopics((topic, channel) => topic.startsWith(SENSOR_PREFIX) && messageType(channel) === VN300_TYPE, (_topic, m) => {
        const [x, y, z, w] = Array.from(m.quaternion_xyzw as ArrayLike<number>);
        set({
            quaternion: { x, y, z, w },
            omega: Array.from(m.omega_rad),
            velNed: Array.from(m.vel_ned_ms),
            velBody: Array.from(m.vel_body_ms),
            accelBody: Array.from(m.linear_accel_body_ms2),
            insStatus: m.ins_status,
            status: m.status,
            reason: m.reason,
        });
    }));
