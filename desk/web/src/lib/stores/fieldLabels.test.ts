import { describe, expect, it } from 'vitest';
import { distinctLabels, fieldLabel } from './fieldLabels';

describe('readable field labels', () => {
    it("the topic's last segment and the field's last segment (vn300 · pitch)", () => {
        expect(fieldLabel('/fcs/vn300', { segments: ['quaternion_xyzw', 'pitch'], last: 'euler' })).toBe('vn300 · pitch');
        expect(fieldLabel('/fcs/vn300', { segments: ['ins_status'], last: 'key' })).toBe('vn300 · ins_status');
    });

    it("an array element keeps its array's name; an x / y / z / w its parent's", () => {
        expect(fieldLabel('/fcs/vn300', { segments: ['vel_body_ms', '0'], last: 'element' })).toBe('vn300 · vel_body_ms 0');
        expect(fieldLabel('/fcs/sample', { segments: ['actuator_positions_rad', 'flap_P'], last: 'element' })).toBe('sample · actuator_positions_rad flap_P');
        expect(fieldLabel('/tf', { segments: ['transforms', 'base_link', 'transform', 'translation', 'z'], last: 'key' })).toBe('tf · translation z');
    });

    it('a topic with underscores keeps its real last segment', () => {
        expect(fieldLabel('/fcs/actuator_commands', { segments: ['angle_commands_rad', 'flap_P'], last: 'element' })).toBe('actuator_commands · angle_commands_rad flap_P');
    });

    it('labels stay distinct: fields that would read the same show their whole path', () => {
        const labels = distinctLabels(new Map([
            ['a_imu_orientation_pitch', { topic: '/a', path: { segments: ['imu', 'orientation', 'pitch'], last: 'euler' as const } }],
            ['a_ref_orientation_pitch', { topic: '/a', path: { segments: ['ref', 'orientation', 'pitch'], last: 'euler' as const } }],
            ['a_speed', { topic: '/a', path: { segments: ['speed'], last: 'key' as const } }],
        ]));
        expect(labels.get('a_imu_orientation_pitch')).toBe('a · imu orientation pitch');
        expect(labels.get('a_ref_orientation_pitch')).toBe('a · ref orientation pitch');
        expect(labels.get('a_speed')).toBe('a · speed');
    });

    it('fields alike across array elements (TF frames) take the element\'s name first: tf · base_link translation z', () => {
        const tf = (frame: string) => ({ topic: '/tf', path: { segments: ['transforms', frame, 'transform', 'translation', 'z'], last: 'key' as const, elements: [1] } });
        const labels = distinctLabels(new Map([['tf_a', tf('base_link')], ['tf_b', tf('a121_left')]]));
        expect(labels.get('tf_a')).toBe('tf · base_link translation z');
        expect(labels.get('tf_b')).toBe('tf · a121_left translation z');
    });
});
