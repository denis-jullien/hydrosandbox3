import { describe, expect, it } from 'vitest';
import { MAX_ARRAY, MAX_FIELDS, flattenMessage, topicPrefix, type FieldPath } from './flatten';

describe('any ROS message as flat numeric fields (the dashboard knows no message type in advance)', () => {
    it('names a field by its topic and path; the header and strings are left out; booleans are 0 / 1, int64 a number', () => {
        const msg = {
            header: { stamp: { sec: 5, nanosec: 1 }, frame_id: 'map' },
            radiation_type: 1, range: 0.34, label: 'a121', valid: true, count: 12n,
            nested: { a: { b: -2 } },
        };
        expect(flattenMessage(topicPrefix('/fcs/sensor/a121_left'), msg)).toEqual({
            fcs_sensor_a121_left_radiation_type: 1, fcs_sensor_a121_left_range: 0.34, fcs_sensor_a121_left_valid: 1,
            fcs_sensor_a121_left_count: 12, fcs_sensor_a121_left_nested_a_b: -2,
        });
    });

    it('numeric arrays named by the nearest string array of the same length declared before them (JointState), else indexed; typed arrays too', () => {
        const js = { header: {}, name: ['flap_P', 'flap_S'], position: Float64Array.from([0.1, -0.2]), velocity: [], effort: [1, 2] };
        expect(flattenMessage('joint_states', js)).toEqual({
            joint_states_position_flap_P: 0.1, joint_states_position_flap_S: -0.2,
            joint_states_effort_flap_P: 1, joint_states_effort_flap_S: 2,
        });
        expect(flattenMessage('aux', { values: Float32Array.from([3, 4]) })).toEqual({ aux_values_0: 3, aux_values_1: 4 });
    });

    it('two name arrays of the same length: each values array takes the one declared just before it (PlantSample)', () => {
        const sample = {
            actuator_names: ['flap_P', 'flap_S'], actuator_positions_rad: [0.1, 0.2],
            rangefinder_names: ['a121_left', 'a121_right'], rangefinder_distances_m: [0.5, 0.6],
        };
        expect(flattenMessage('s', sample)).toEqual({
            s_actuator_positions_rad_flap_P: 0.1, s_actuator_positions_rad_flap_S: 0.2,
            s_rangefinder_distances_m_a121_left: 0.5, s_rangefinder_distances_m_a121_right: 0.6,
        });
    });

    it("an array of messages is named by each element's first string field (TF's child_frame_id), else indexed", () => {
        const tf = { transforms: [{ header: { frame_id: 'map' }, child_frame_id: 'base_link', transform: { translation: { x: 1, y: 2, z: 0.3 } } }] };
        expect(flattenMessage('tf', tf)).toEqual({
            tf_transforms_base_link_transform_translation_x: 1, tf_transforms_base_link_transform_translation_y: 2,
            tf_transforms_base_link_transform_translation_z: 0.3,
        });
        expect(flattenMessage('p', { pts: [{ v: 1 }, { v: 2 }] })).toEqual({ p_pts_0_v: 1, p_pts_1_v: 2 });
    });

    it('an orientation (x, y, z, w) also gives its roll, pitch and yaw in degrees', () => {
        const h = (15 * Math.PI) / 180; // 30° of pitch
        const f = flattenMessage('pose', { orientation: { x: 0, y: Math.sin(h), z: 0, w: Math.cos(h) } })!;
        expect(f.pose_orientation_w).toBeCloseTo(Math.cos(h), 12);
        expect(f.pose_orientation_pitch).toBeCloseTo(30, 6);
        expect(f.pose_orientation_roll).toBeCloseTo(0, 6);
        expect(f.pose_orientation_yaw).toBeCloseTo(0, 6);
    });

    it('so does a 4-element array named …xyzw (Vn300 quaternion_xyzw)', () => {
        const h = (15 * Math.PI) / 180;
        const f = flattenMessage('vn', { quaternion_xyzw: Float32Array.from([0, Math.sin(h), 0, Math.cos(h)]) })!;
        expect(f.vn_quaternion_xyzw_1).toBeCloseTo(Math.sin(h), 6);
        expect(f.vn_quaternion_xyzw_pitch).toBeCloseTo(30, 4);
        expect(f.vn_quaternion_xyzw_roll).toBeCloseTo(0, 4);
    });

    it('a message with an array longer than MAX_ARRAY (an image, a cloud, a map) or more than MAX_FIELDS fields gives none (null: its topic is dropped)', () => {
        expect(flattenMessage('m', { big: new Float64Array(MAX_ARRAY + 1), x: 1 })).toBeNull();
        expect(flattenMessage('m', { big: new Float64Array(MAX_ARRAY), x: 1 })).not.toBeNull();
        const wide = Object.fromEntries(Array.from({ length: MAX_FIELDS + 1 }, (_, i) => [`f${i}`, i]));
        expect(flattenMessage('w', wide)).toBeNull();
    });

    it('names are safe identifiers (a frame or joint name with other characters)', () => {
        expect(flattenMessage('j', { name: ['a.b-c'], position: [1] })).toEqual({ j_position_a_b_c: 1 });
    });

    it("records each field's path: its names, what the last one is (a key, an element, a derived angle) and which are array elements' names", () => {
        const paths = new Map<string, FieldPath>();
        flattenMessage('fcs_vn300', { quaternion_xyzw: [0, 0, 0, 1], vel_body_ms: [1, 2, 3], ins_status: 2 }, paths);
        expect(paths.get('fcs_vn300_quaternion_xyzw_pitch')).toEqual({ segments: ['quaternion_xyzw', 'pitch'], last: 'euler', elements: [] });
        expect(paths.get('fcs_vn300_vel_body_ms_0')).toEqual({ segments: ['vel_body_ms', '0'], last: 'element', elements: [1] });
        expect(paths.get('fcs_vn300_ins_status')).toEqual({ segments: ['ins_status'], last: 'key', elements: [] });

        flattenMessage('fcs_sample', { actuator_names: ['flap_P'], actuator_positions_rad: [0.1] }, paths);
        expect(paths.get('fcs_sample_actuator_positions_rad_flap_P')).toEqual({ segments: ['actuator_positions_rad', 'flap_P'], last: 'element', elements: [1] });

        flattenMessage('tf', { transforms: [{ child_frame_id: 'base_link', transform: { translation: { x: 1, y: 2, z: 3 } } }] }, paths);
        expect(paths.get('tf_transforms_base_link_transform_translation_z')).toEqual({ segments: ['transforms', 'base_link', 'transform', 'translation', 'z'], last: 'key', elements: [1] });
    });
});
