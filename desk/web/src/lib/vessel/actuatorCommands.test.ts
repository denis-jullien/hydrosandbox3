import { describe, expect, it } from 'vitest';
import { pairByThing } from './actuatorCommands';

describe('actuators by thing', () => {
    it('actuator ticks pair command and state by thing through SceneControl', () => {
        // /fcs/scene: a control drives one or more things (no sign, no ratio: CommandEntry of the core)
        const controls = [
            { control: 'elevator_p_cmd', thing: 'elevator_left', kind: 'angle_rad' },
            { control: 'elevator_p_cmd', thing: 'elevator_right', kind: 'angle_rad' },
            { control: 'shaft_cmd', thing: 'propeller', kind: 'shaft_speed_revps' },
        ];
        // /fcs/actuators/command: control names; /fcs/actuators/state: "<thing>.angle", "<thing>.speed"
        const command = { names: ['elevator_p_cmd', 'shaft_cmd'], values: [0.05, 40] };
        const state = { names: ['elevator_left.angle', 'elevator_right.angle', 'propeller.speed'], values: [0.04, 0.045, 38] };
        const by = pairByThing(controls, command, state);
        expect([...by.keys()]).toEqual(['elevator_left', 'elevator_right', 'propeller']);
        expect(by.get('elevator_left')).toEqual({ thing: 'elevator_left', control: 'elevator_p_cmd', kind: 'angle_rad', command: 0.05, state: 0.04 });
        expect(by.get('elevator_right')!.command).toBe(0.05);
        expect(by.get('elevator_right')!.state).toBe(0.045);
        expect(by.get('propeller')).toEqual({ thing: 'propeller', control: 'shaft_cmd', kind: 'shaft_speed_revps', command: 40, state: 38 });
        // a topic not heard yet: NaN, not 0
        const none = pairByThing(controls, null, null);
        expect(Number.isNaN(none.get('propeller')!.command)).toBe(true);
        expect(Number.isNaN(none.get('propeller')!.state)).toBe(true);
    });
});
