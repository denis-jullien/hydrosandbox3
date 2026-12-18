import { describe, expect, it } from 'vitest';
import { get, writable } from 'svelte/store';
import type { NodeParam } from '$lib/vessel/nodeParams';
import type { Configuration } from '$lib/types';
import { canopenName, canopenRows, canopenSource, nodeRows, nodeSource, simRows } from './adapters';

const np = (key: string, value: number | boolean | string, extra: Partial<NodeParam> = {}): NodeParam => ({
    name: `/fcs_sifly_controller.${key}`, key, kind: 'float', value, min: undefined, max: undefined, step: undefined, readOnly: false, description: '', options: undefined, unit: '', ...extra,
});

describe('node rows', () => {
    it('grouped by dotted namespace, labelled by the last segment, the unit from a trailing [unit]', () => {
        const rows = nodeRows([np('height[m]', 0.3, { min: -0.5, max: 1 }), np('tuning.weight.height', 400, { description: 'w' })]);
        expect(rows.map((r) => [r.group, r.label, r.unit, r.value, r.min, r.max])).toEqual([
            ['', 'height', 'm', 0.3, -0.5, 1],
            ['tuning.weight', 'height', '', 400, undefined, undefined],
        ]);
        expect(rows[1]).toMatchObject({ name: '/fcs_sifly_controller.tuning.weight.height', description: 'w', kind: 'float' });
    });

    it("the node's unit; radians shown in degrees (value, range and step scaled)", () => {
        const rows = nodeRows([np('speed', 6, { unit: 'm/s', min: 4, max: 15 }), np('turn_rate', Math.PI / 4, { unit: 'rad/s', min: -Math.PI / 2, max: Math.PI / 2, step: Math.PI / 180 })]);
        expect(rows[0]).toMatchObject({ unit: 'm/s', value: 6, min: 4, max: 15 });
        expect(rows[1].unit).toBe('°/s');
        for (const [k, v] of [['value', 45], ['min', -90], ['max', 90], ['step', 1]] as const) expect(rows[1][k] as number).toBeCloseTo(v, 9);
    });

    it('a write in degrees goes to the node in radians', () => {
        const params = writable([np('turn_rate', 0, { unit: 'rad/s' }), np('speed', 6, { unit: 'm/s' })]);
        const sent: [string, unknown][] = [];
        const src = nodeSource('c', 'Controller', { params, set: (name, value) => sent.push([name, value]) });
        get(src.rows);
        src.set('/fcs_sifly_controller.turn_rate', 30);
        src.set('/fcs_sifly_controller.speed', 7);
        expect(sent[0][0]).toBe('/fcs_sifly_controller.turn_rate');
        expect(sent[0][1] as number).toBeCloseTo(Math.PI / 6, 12);
        expect(sent[1]).toEqual(['/fcs_sifly_controller.speed', 7]);
    });

    it("a string's fixed values carried as its options", () => {
        const rows = nodeRows([np('model', 'jonswap', { kind: 'string', options: ['none', 'jonswap'] }), np('note', 'x', { kind: 'string' })]);
        expect(rows.map((r) => [r.label, r.options])).toEqual([['model', ['none', 'jonswap']], ['note', undefined]]);
        expect('options' in rows[1]).toBe(false);
    });
});

describe('simulator rows', () => {
    it('from its descriptors, once a value is known', () => {
        const rows = simRows({
            descriptors: [{ name: 'k', label: 'Gain', unit: 'N', group: 'Setpoints', min: 0, max: 5 }, { name: 'z', label: 'Z', unit: '', group: 'G' }],
            values: { k: 2 },
        });
        expect(rows).toEqual([{ name: 'k', label: 'Gain', unit: 'N', group: 'Setpoints', kind: 'float', value: 2, min: 0, max: 5, step: undefined, readOnly: false, description: 'k' }]);
    });
});

describe('CANopen rows', () => {
    const config: Configuration = {
        '0x2000': { name: 'PID Pitch', subIndices: {
            '0': { name: 'NrOfObjects', dataTypeCode: 'UNSIGNED8' },
            '1': { name: 'Kp', dataTypeCode: 'REAL32', lowLimit: 0, highLimit: 10 },
            '2': { name: 'Enable', dataTypeCode: 'BOOLEAN' },
            '3': { name: 'Ti[s]', dataTypeCode: 'REAL32' },
        } },
    };
    it('an object is a group, a sub-index a row; limits only when declared; the unit from the name', () => {
        const rows = canopenRows(config, { '0x2000_1': 2.5, '0x2000_2': true, '0x2000_3': 400 });
        expect(rows.map((r) => [r.name, r.group, r.label, r.unit, r.kind, r.value, r.min, r.max])).toEqual([
            [canopenName('0x2000', '1'), 'PID Pitch', 'Kp', '', 'float', 2.5, 0, 10],
            [canopenName('0x2000', '2'), 'PID Pitch', 'Enable', '', 'bool', true, undefined, undefined],
            [canopenName('0x2000', '3'), 'PID Pitch', 'Ti', 's', 'float', 400, undefined, undefined],
        ]);
        expect(canopenName('0x2000', '1')).toBe('/fcs_canopen.obj_0x2000_1');
    });
    it('writes through telemetry.setParameter (object, sub-index)', () => {
        const calls: [string, string, number | boolean][] = [];
        const t = Object.assign(writable({ config, params: { '0x2000_1': 2.5 } }), { setParameter: (o: string, s: string, v: number | boolean) => calls.push([o, s, v]) });
        const src = canopenSource(t);
        expect(get(src.rows)).toHaveLength(1);
        src.set('/fcs_canopen.obj_0x2000_1', 3);
        expect(calls).toEqual([['0x2000', '1', 3]]);
    });

    it('no rows while disconnected (telemetry keeps its CANopen state across a disconnect)', () => {
        const t = Object.assign(writable({ connected: false, config, params: { '0x2000_1': 2.5 } }), { setParameter: () => {} });
        expect(get(canopenSource(t).rows)).toEqual([]);
    });
});

