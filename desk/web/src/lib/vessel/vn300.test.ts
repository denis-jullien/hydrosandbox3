import { beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const { vn300 } = await import('./vn300');

const stamp = { sec: 12, nanosec: 500_000_000 };

describe('vn300', () => {
    beforeEach(() => fakeBridge.reset());

    it('vn300 reads Vn300Sample from /fcs/sensors/<name>', () => {
        fakeBridge.setConnected(true);
        // the MiniPOC names its VN-300 "imu", the SiFly "vn300" (vessels/*/plant.py): the type tells
        fakeBridge.advertise('/fcs/sensors/imu', bridgeName('hs_interfaces/Vn300Sample'), bridgeSchema('hs_interfaces/Vn300Sample'));
        fakeBridge.advertise('/fcs/sensors/radar_port', bridgeName('hs_interfaces/RadarSample'), bridgeSchema('hs_interfaces/RadarSample'));
        const seen: unknown[] = [];
        const off = vn300.subscribe((v) => seen.push(v));
        expect(fakeBridge.active()).toEqual(['/fcs/sensors/imu']);
        fakeBridge.publish('/fcs/sensors/imu', {
            stamp, quaternion_xyzw: [0, 0, 0.6, 0.8], omega_rad: [0.1, 0.2, 0.3], vel_ned_ms: [5, 1, 0],
            vel_body_ms: [5.1, 0, 0], linear_accel_ned_ms2: [0, 0, 0], linear_accel_body_ms2: [0.5, 0, -0.1],
            ins_status: 2, acceleration_valid: true, imu_accel_body_ms2: [], imu_gyro_rad: [], status: 3, reason: '',
        });
        const v = get(vn300)!;
        expect(v.quaternion).toEqual({ x: 0, y: 0, z: 0.6, w: 0.8 });
        expect(v.omega).toEqual([0.1, 0.2, 0.3]);
        expect(v.velNed).toEqual([5, 1, 0]);
        expect(v.velBody).toEqual([5.1, 0, 0]);
        expect(v.accelBody).toEqual([0.5, 0, -0.1]);
        expect(v.insStatus).toBe(2);
        expect(v.status).toBe(3);
        off();
    });
});
