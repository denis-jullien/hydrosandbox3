// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const { graphConfig } = await import('./graph-config');
const { telemetry } = await import('./telemetry');
const { STAT_ROLES } = await import('$lib/types');

const advertise = (topic: string, type: string) => fakeBridge.advertise(topic, bridgeName(type), bridgeSchema(type));
const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve(null)));

function emptySetup() {
    for (const plot of get(graphConfig).plots) graphConfig.removePlot(plot.id);
    for (const role of STAT_ROLES) graphConfig.setStat(role, '');
}

describe('telemetry', () => {
    beforeEach(() => {
        fakeBridge.reset();
        emptySetup();
    });

    it('a topic is not subscribed until a plot uses it', async () => {
        const stop = telemetry.stream();
        fakeBridge.setConnected(true);
        advertise('/fcs/plant/truth', 'hs_interfaces/PlantTruth');
        advertise('/fcs/sensors/imu', 'hs_interfaces/Vn300Sample');
        advertise('/fcs/sensors/radar_port', 'hs_interfaces/RadarSample');
        advertise('/fcs/actuators/state', 'hs_interfaces/ActuatorState');
        await frame();
        // the fields come from the schema of the advertise message: nothing is subscribed
        expect(fakeBridge.subscribed).toEqual([]);
        const fields = get(graphConfig).availableFields;
        expect(fields).toContain('fcs_plant_truth_velocity_body_ms_0');
        expect(fields).toContain('fcs_sensors_imu_quaternion_xyzw_pitch');
        expect(fields).toContain('fcs_sensors_radar_port_distance_m');

        // a plot of one field: its topic only
        graphConfig.addPlot();
        const plot = get(graphConfig).plots.at(-1)!.id;
        graphConfig.addSeries(plot, { key: 'fcs_plant_truth_velocity_body_ms_0', label: 'Speed', units: 'm/s' });
        expect(fakeBridge.active()).toEqual(['/fcs/plant/truth']);

        // a pattern: the topics with a field that it matches (the VN-300, not the radar)
        graphConfig.addSeries(plot, { key: 'fcs_sensors_*_quaternion_xyzw_pitch', label: 'Pitch', units: 'deg' });
        expect(fakeBridge.active()).toEqual(['/fcs/plant/truth', '/fcs/sensors/imu']);

        // a field of a list known only from the messages (names / values): the topic of the list
        graphConfig.setStat('status', 'fcs_actuators_state_values_elevator_angle');
        expect(fakeBridge.active()).toEqual(['/fcs/actuators/state', '/fcs/plant/truth', '/fcs/sensors/imu']);

        // a field no longer used: its topic is let go
        graphConfig.removeSeries(plot, 'fcs_plant_truth_velocity_body_ms_0');
        graphConfig.setStat('status', '');
        expect(fakeBridge.active()).toEqual(['/fcs/sensors/imu']);

        // a message of a used topic: its row, paced by the top-level stamp
        for (let i = 0; i < 40; i++) {
            fakeBridge.publish('/fcs/sensors/imu', {
                stamp: { sec: 10, nanosec: i * 20_000_000 }, quaternion_xyzw: [0, 0, 0, 1], omega_rad: [0, 0, 0],
                vel_ned_ms: [0, 0, 0], vel_body_ms: [0, 0, 0], linear_accel_ned_ms2: [0, 0, 0], linear_accel_body_ms2: [0, 0, 0],
                ins_status: 0, acceleration_valid: true, imu_accel_body_ms2: [], imu_gyro_rad: [], status: 3, reason: '',
            });
            await new Promise((r) => setTimeout(r, 15));
        }
        await frame();
        expect((get(telemetry).data.get('time') ?? []).length).toBeGreaterThan(0);
        stop();
        expect(fakeBridge.active()).toEqual([]);
    });

    it('a Height-only plot gets rows from /tf alone', async () => {
        const stop = telemetry.stream();
        fakeBridge.setConnected(true);
        advertise('/tf', 'tf2_msgs/TFMessage');
        advertise('/fcs/plant/truth', 'hs_interfaces/PlantTruth');
        graphConfig.addPlot();
        const plot = get(graphConfig).plots.at(-1)!.id;
        const HEIGHT = 'tf_transforms_base_link_transform_translation_z';
        graphConfig.addSeries(plot, { key: HEIGHT, label: 'Height', units: 'm' });
        expect(fakeBridge.active()).toEqual(['/tf']);
        // the plant's map -> base_link, each 20 ms of sim time (ENU: z up)
        for (let i = 0; i < 40; i++) {
            fakeBridge.publish('/tf', { transforms: [{
                header: { stamp: { sec: 20, nanosec: i * 20_000_000 }, frame_id: 'map' }, child_frame_id: 'base_link',
                transform: { translation: { x: 0, y: 0, z: 0.5 }, rotation: { x: 0, y: 0, z: 0, w: 1 } },
            }] });
            await new Promise((r) => setTimeout(r, 15));
        }
        await frame();
        const data = get(telemetry).data;
        expect((data.get('time') ?? []).length).toBeGreaterThan(0);
        expect(data.get(HEIGHT)!.at(-1)).toBe(0.5);
        stop();
    });
});
