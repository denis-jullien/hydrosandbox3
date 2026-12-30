import { describe, expect, it } from 'vitest';
import { expandSeries, guessUnits, statField, topicWanted, usedFields } from './graphFields';

const fields = [
    'fcs_sample_actuator_positions_rad_flap_P', 'fcs_sample_actuator_positions_rad_flap_S',
    'fcs_actuator_commands_angle_commands_rad_flap_P', 'fcs_actuator_commands_angle_commands_rad_flap_S',
    'fcs_forces_elev_S_wrench_force_z', 'fcs_forces_elev_S_wrench_force_x', 'fcs_vn300_ins_status',
];

// A series key with '*' stands for every field it matches: the defaults name no vessel's actuators,
// sensors or wings, and the fields are whatever the topics carry.
describe('series patterns', () => {
    it('a plain key is itself, seen or not', () => {
        const s = [{ key: 'fcs_vn300_ins_status', label: 'INS', units: '' }, { key: 'nowhere', label: 'N', units: 'm' }];
        expect(expandSeries(s, fields)).toEqual(s);
    });

    it("a pattern is one series per matching field, labelled by what '*' matched", () => {
        expect(expandSeries([{ key: 'fcs_sample_actuator_positions_rad_*', label: 'Position', units: 'rad' }], fields)).toEqual([
            { key: 'fcs_sample_actuator_positions_rad_flap_P', label: 'Position flap_P', units: 'rad' },
            { key: 'fcs_sample_actuator_positions_rad_flap_S', label: 'Position flap_S', units: 'rad' },
        ]);
        expect(expandSeries([{ key: 'fcs_forces_*_wrench_force_z', label: 'Lift', units: 'N' }], fields))
            .toEqual([{ key: 'fcs_forces_elev_S_wrench_force_z', label: 'Lift elev_S', units: 'N' }]);
    });

    it("a pattern's band pattern pairs each field with its own (a position with its command)", () => {
        const s = [{ key: 'fcs_sample_actuator_positions_rad_*', label: 'Position', units: 'rad', bandWith: 'fcs_actuator_commands_angle_commands_rad_*' }];
        expect(expandSeries(s, fields).map((e) => e.bandWith)).toEqual([
            'fcs_actuator_commands_angle_commands_rad_flap_P', 'fcs_actuator_commands_angle_commands_rad_flap_S',
        ]);
    });

    it('a field matched twice is one series (the first)', () => {
        const s = [{ key: 'fcs_forces_elev_S_wrench_force_z', label: 'Z', units: 'N' }, { key: 'fcs_forces_*', label: 'F', units: 'N' }];
        expect(expandSeries(s, fields).map((e) => e.key)).toEqual(['fcs_forces_elev_S_wrench_force_z', 'fcs_forces_elev_S_wrench_force_x']);
    });
});

describe('the fields that keep a history', () => {
    it("every plotted series (patterns expanded) and every stat card's field", () => {
        const config = {
            plots: [{ id: 0, series: [{ key: 'fcs_sample_actuator_positions_rad_*', label: 'P', units: 'rad' }] }],
            stats: { status: 'fcs_vn300_ins_status', speed: '', height: '', target: '', pitch: '', roll: '' },
        };
        expect([...usedFields(config, fields)].sort()).toEqual([
            'fcs_sample_actuator_positions_rad_flap_P', 'fcs_sample_actuator_positions_rad_flap_S', 'fcs_vn300_ins_status',
        ]);
    });
});

describe("a new series' units, guessed from its field name", () => {
    it('a unit in the name (the contract names carry them), the Euler angles in degrees, ROS message field names', () => {
        expect(guessUnits('fcs_vn300_vel_body_ms_0')).toBe('m/s');
        expect(guessUnits('fcs_sample_actuator_positions_rad_flap_P')).toBe('rad');
        expect(guessUnits('fcs_sample_rangefinder_distances_m_a121_left')).toBe('m');
        expect(guessUnits('fcs_sample_shaft_speeds_revps_port')).toBe('rev/s');
        expect(guessUnits('fcs_vn300_linear_accel_body_ms2_2')).toBe('m/s²');
        expect(guessUnits('fcs_vn300_quaternion_xyzw_pitch')).toBe('deg');
        expect(guessUnits('tf_transforms_base_link_transform_translation_z')).toBe('m');
        expect(guessUnits('fcs_forces_elev_S_wrench_force_z')).toBe('N');
        expect(guessUnits('fcs_forces_elev_S_wrench_torque_y')).toBe('Nm');
        expect(guessUnits('fcs_velocity_twist_angular_z')).toBe('rad/s');
        expect(guessUnits('fcs_sensor_a121_left_range')).toBe('m');
        expect(guessUnits('fcs_view_hinges_load_nm_rake_port')).toBe('N·m');
        expect(guessUnits('joint_states_position_flap_P')).toBe('rad');
        expect(guessUnits('fcs_vn300_ins_status')).toBe('');
    });
});

describe('topicWanted', () => {
    // A list head stands for elements whose names only the messages give (any [A-Za-z0-9_]+). A pattern
    // wants the topic when some element name can complete a match: the text before its first '*' and
    // the head are a prefix one of the other. Matching against head + 'x' is too tight: the default
    // Angle pattern would not subscribe /fcs/actuators/state ("<head>x" does not end in "_angle").
    const state = { fields: new Map(), lists: ['fcs_actuators_state_values_'] };
    it('a pattern wants a topic whose list elements can match it', () => {
        expect(topicWanted(state, ['fcs_actuators_state_values_*_angle'])).toBe(true);
        expect(topicWanted(state, ['fcs_actuators_state_values_elev*'])).toBe(true);
        expect(topicWanted(state, ['fcs_actuators_command_values_*'])).toBe(false);
        expect(topicWanted(state, ['fcs_actuators_state_values_elevator_angle'])).toBe(true);
        expect(topicWanted(state, ['fcs_actuators_state_epoch'])).toBe(false);
    });
});

describe('the INS status card field', () => {
    it("the status pattern matches the sample status, not the VN-300 register ins_status", () => {
        const f = ['fcs_sensors_imu_ins_status', 'fcs_sensors_imu_status', 'fcs_sensors_radar_port_status'];
        expect(statField('fcs_sensors_*_status', f)).toBe('fcs_sensors_imu_status');
    });
    it('a radar topic listed before the VN-300 topic does not take the card; no VN-300: no field', () => {
        const radar = ['fcs_sensors_radar_port_distance_m', 'fcs_sensors_radar_port_status'];
        const imu = ['fcs_sensors_imu_ins_status', 'fcs_sensors_imu_status'];
        expect(statField('fcs_sensors_*_status', [...radar, ...imu])).toBe('fcs_sensors_imu_status');
        expect(statField('fcs_sensors_*_status', radar)).toBe('');
    });
});
