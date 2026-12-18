import { describe, expect, it } from 'vitest';
import { bridgeValue, constraintUnit, enumOptions, nodeParamRows, paramGroups, type RosParamDescriptor } from './nodeParams';

// rcl_interfaces/ParameterType: 1 bool, 2 integer, 3 double, 4 string, 7 integer array.
const d = (name: string, type: number, extra: Partial<RosParamDescriptor> = {}): RosParamDescriptor => ({ name, type, ...extra });

describe("a node's parameters, derived from the node", () => {
    const listed = [
        { name: '/fcs_waves.height_m', value: 0.1 },
        { name: '/fcs_waves.components', value: 24 },
        { name: '/fcs_waves.model', value: 'jonswap' },
        { name: '/fcs_waves.swell.period', value: 5 },
        { name: '/fcs_waves.enabled', value: true },
        { name: '/fcs_waves.bins', value: [1, 2] },
        { name: '/fcs_waves.use_sim_time', value: false },
        { name: '/fcs_waves.start_type_description_service', value: true },
        { name: '/fcs_minipoc_controller.speed', value: 4 },
    ];
    const descriptors = [
        d('height_m', 3, { floating_point_range: [{ from_value: 0, to_value: 3, step: 0 }], description: 'significant height' }),
        d('components', 2, { integer_range: [{ from_value: 1, to_value: 64, step: 1 }] }),
        d('model', 4, { read_only: true }),
        d('swell.period', 3, { floating_point_range: [{ from_value: 0.5, to_value: 20, step: 0.5 }] }),
        d('enabled', 1),
        d('bins', 7),
    ];

    it("types, ranges, steps and read-only flags come from the descriptors; only the node's own, nothing keyed on names", () => {
        expect(nodeParamRows('fcs_waves', listed, descriptors)).toEqual([
            { name: '/fcs_waves.components', key: 'components', kind: 'int', value: 24, min: 1, max: 64, step: 1, readOnly: false, description: '', unit: '' },
            { name: '/fcs_waves.enabled', key: 'enabled', kind: 'bool', value: true, min: undefined, max: undefined, step: undefined, readOnly: false, description: '', unit: '' },
            { name: '/fcs_waves.height_m', key: 'height_m', kind: 'float', value: 0.1, min: 0, max: 3, step: undefined, readOnly: false, description: 'significant height', unit: '' },
            { name: '/fcs_waves.model', key: 'model', kind: 'string', value: 'jonswap', min: undefined, max: undefined, step: undefined, readOnly: true, description: '', unit: '' },
            { name: '/fcs_waves.swell.period', key: 'swell.period', kind: 'float', value: 5, min: 0.5, max: 20, step: 0.5, readOnly: false, description: '', unit: '' },
        ]);
    });

    // An integer range arrives decoded as int64 — BigInt (the sidebar's unit scaling threw "Cannot mix
    // BigInt and other types"): plain numbers on the row.
    it('an integer range decoded as BigInt becomes numbers', () => {
        const [row] = nodeParamRows('fcs_waves', [{ name: '/fcs_waves.components', value: 24 }],
            [d('components', 2, { integer_range: [{ from_value: 1n as never, to_value: 64n as never, step: 1n as never }] })]);
        expect([row.min, row.max, row.step]).toEqual([1, 64, 1]);
        expect(typeof row.min).toBe('number');
    });

    it('groups rows by their dotted namespace, the un-namespaced first, each labelled by its last segment', () => {
        const rows = nodeParamRows('fcs_waves', listed, descriptors);
        expect(paramGroups(rows).map((g) => [g.namespace, g.rows.map((r) => r.label)])).toEqual([
            ['', ['components', 'enabled', 'height_m', 'model']],
            ['swell', ['period']],
        ]);
        const nested = [
            { ...rows[0], key: 'tuning.weight.height' }, { ...rows[0], key: 'speed' },
            { ...rows[0], key: 'tuning.observer.time_constant' }, { ...rows[0], key: 'tuning.weight.turn_rate' },
        ];
        expect(paramGroups(nested).map((g) => [g.namespace, g.rows.map((r) => r.label)])).toEqual([
            ['', ['speed']], ['tuning.observer', ['time_constant']], ['tuning.weight', ['height', 'turn_rate']],
        ]);
    });

    it('without descriptors (no describe service): the kind from the value, no range', () => {
        const rows = nodeParamRows('fcs_waves', listed, []);
        expect(rows.map((r) => [r.key, r.kind, r.min])).toEqual([
            ['components', 'float', undefined], ['enabled', 'bool', undefined], ['height_m', 'float', undefined],
            ['model', 'string', undefined], ['swell.period', 'float', undefined],
        ]);
    });

    it('writes each kind as ROS takes it: an integer untagged, a double float64 (a float is rejected by an integer)', () => {
        const [comp, en, h, model] = nodeParamRows('fcs_waves', listed, descriptors);
        expect(bridgeValue(comp, 24.4)).toEqual({ name: '/fcs_waves.components', value: 24 });
        expect(bridgeValue(h, 1)).toEqual({ name: '/fcs_waves.height_m', value: 1, type: 'float64' });
        expect(bridgeValue(en, false)).toEqual({ name: '/fcs_waves.enabled', value: false });
        expect(bridgeValue(model, 'pm')).toEqual({ name: '/fcs_waves.model', value: 'pm' });
    });
});

describe("a string parameter's fixed values (additional_constraints)", () => {
    it('{"enum": [...]} of strings is the list; anything else is ignored', () => {
        expect(enumOptions('{"enum": ["none", "regular", "jonswap"]}')).toEqual(['none', 'regular', 'jonswap']);
        expect(enumOptions('{"enum": ["a", "b", "a"]}')).toEqual(['a', 'b']);
        expect(enumOptions(undefined)).toBeUndefined();
        expect(enumOptions('')).toBeUndefined();
        expect(enumOptions('one of none, regular')).toBeUndefined();          // not JSON
        expect(enumOptions('{"enum": ')).toBeUndefined();
        expect(enumOptions('["none", "regular"]')).toBeUndefined();            // wrong shape
        expect(enumOptions('"none"')).toBeUndefined();
        expect(enumOptions('null')).toBeUndefined();
        expect(enumOptions('{"values": ["none"]}')).toBeUndefined();
        expect(enumOptions('{"enum": "none"}')).toBeUndefined();
        expect(enumOptions('{"enum": ["none", 1]}')).toBeUndefined();          // non-string items
        expect(enumOptions('{"enum": [null]}')).toBeUndefined();
        expect(enumOptions('{"enum": []}')).toBeUndefined();                   // empty
    });

    it('a string row carries them; other kinds, other constraints and no descriptor do not', () => {
        const listed = [
            { name: '/fcs_waves.model', value: 'jonswap' }, { name: '/fcs_waves.preset', value: 'custom' },
            { name: '/fcs_waves.note', value: 'x' }, { name: '/fcs_waves.count', value: 3 },
        ];
        const choice = '{"enum": ["none", "regular", "jonswap"]}';
        const descriptors = [
            d('model', 4, { additional_constraints: choice }), d('preset', 4, { additional_constraints: '{"enum": ["calm", "design"]}' }),
            d('note', 4, { additional_constraints: 'free text' }), d('count', 2, { additional_constraints: choice }),
        ];
        expect(nodeParamRows('fcs_waves', listed, descriptors).map((r) => [r.key, r.options])).toEqual([
            ['count', undefined], ['model', ['none', 'regular', 'jonswap']], ['note', undefined], ['preset', ['calm', 'design']],
        ]);
        expect(nodeParamRows('fcs_waves', listed, []).every((r) => r.options === undefined)).toBe(true);
    });
});

// The controller declares each quantity's unit in additional_constraints (fcs-sandbox2 751ac3b0):
// `{"unit": "m"}`, none for a dimensionless knob — ROS's ParameterDescriptor has no unit field.
describe("a parameter's unit (additional_constraints)", () => {
    it('reads {"unit": ...}; anything else is no unit', () => {
        expect(constraintUnit('{"unit": "rad/s"}')).toBe('rad/s');
        expect(constraintUnit('{"unit": "N·m"}')).toBe('N·m');
        expect(constraintUnit('{"enum": ["a"]}')).toBe('');
        expect(constraintUnit('{"unit": 3}')).toBe('');
        expect(constraintUnit('m/s')).toBe('');                               // not JSON
        expect(constraintUnit(undefined)).toBe('');
    });
    it("a row carries its descriptor's unit", () => {
        const rows = nodeParamRows('fcs_sifly_controller', [{ name: '/fcs_sifly_controller.speed', value: 6 }, { name: '/fcs_sifly_controller.tuning.weight.height', value: 400 }], [
            { name: 'speed', type: 3, additional_constraints: '{"unit": "m/s"}' },
            { name: 'tuning.weight.height', type: 3, additional_constraints: '' },
        ]);
        expect(rows.map((r) => [r.key, r.unit])).toEqual([['speed', 'm/s'], ['tuning.weight.height', '']]);
    });
});

