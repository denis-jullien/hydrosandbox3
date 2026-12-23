import { describe, expect, it } from 'vitest';
import { flattenMessage, topicPrefix } from './flatten';
import { schemaFields } from './schemaFields';
import { bridgeSchema } from '$lib/ros/testing/hsSchemas';

const stamp = { sec: 1, nanosec: 2 };
// One message of each HS type that the plots read, as the bridge decodes it.
const SAMPLES: [string, string, unknown][] = [
    ['/fcs/plant/truth', 'hs_interfaces/PlantTruth', {
        stamp, epoch: 1, step: 5n, command_active: true, position_ned_m: [1, 2, 3], quaternion_wxyz: [1, 0, 0, 0],
        velocity_body_ms: [5, 0, 0], rate_body_rads: [0, 0, 0], command_names: ['elevator_p_cmd', 'shaft_cmd'], command_values: [0.1, 40],
    }],
    ['/fcs/sensors/imu', 'hs_interfaces/Vn300Sample', {
        stamp, quaternion_xyzw: [0, 0, 0, 1], omega_rad: [0, 0, 0], vel_ned_ms: [0, 0, 0], vel_body_ms: [0, 0, 0],
        linear_accel_ned_ms2: [0, 0, 0], linear_accel_body_ms2: [0, 0, 0], ins_status: 2, acceleration_valid: true,
        imu_accel_body_ms2: [0, 0, 9.8], imu_gyro_rad: [0, 0, 0], status: 3, reason: '',
    }],
    ['/fcs/sensors/radar_port', 'hs_interfaces/RadarSample', {
        stamp, distance_m: 0.8, amplitude: 1, status: 0, saturated: false, reason: '', temperature_c: Number.NaN,
    }],
    ['/fcs/actuators/state', 'hs_interfaces/ActuatorState', {
        stamp, epoch: 1, names: ['elevator.angle', 'propeller.speed'], values: [0.05, 38],
    }],
    ['/fcs/actuators/command', 'hs_interfaces/ActuatorCommand', {
        stamp, epoch: 1, answers_step: -1n, names: ['elevator_p_cmd'], values: [0.05],
    }],
    ['/fcs/plant/run', 'hs_interfaces/PlantRun', {
        run_file: '/r.py', craft_name: 'MiniPOC', shape_id: 'a', mechanism_id: 'b', mode: 'realtime', realtime_factor: 1,
        dt_s: 0.005, controller_period_s: 0.05, epoch: 1, paused: false, sensor_names: ['imu'], sensor_periods_s: [0.0025],
        control_names: ['shaft_cmd'], mesh_id: 'c', radar_names: ['radar_port'], radar_half_angle_rad: [0.46],
        density_kgm3: 1025,
    }],
    ['/diagnostics', 'diagnostic_msgs/DiagnosticArray', {
        header: { stamp, frame_id: '' },
        status: [{ level: 1, name: 'hs_plant: timing', message: 'm', hardware_id: '', values: [{ key: 'late', value: '3' }] }],
    }],
];

describe('the fields of a schema', () => {
    it.each(SAMPLES)('%s (%s): each field of a message is in the schema list or under a list of its own', (topic, type, sample) => {
        const prefix = topicPrefix(topic);
        const schema = schemaFields(prefix, bridgeSchema(type))!;
        expect(schema.telemetry).toBe(true);
        const flat = flattenMessage(prefix, sample)!;
        for (const key of Object.keys(flat)) {
            const known = schema.fields.has(key) || schema.lists.some((head) => key.startsWith(head));
            expect(known, `${key} of ${topic}`).toBe(true);
        }
        // and each field of the schema list is in the message
        for (const key of schema.fields.keys()) expect(flat, `${key} of ${topic}`).toHaveProperty(key);
    });

    it('a fixed array longer than MAX_ARRAY is not telemetry; constants are not fields', () => {
        expect(schemaFields('x', 'float64[100] big\n')!.telemetry).toBe(false);
        const s = schemaFields('x', 'uint8 OK=0\nuint8 level\n')!;
        expect([...s.fields.keys()]).toEqual(['x_level']);
    });
});
