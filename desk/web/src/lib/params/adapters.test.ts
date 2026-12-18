import { describe, expect, it } from 'vitest';
import { get, writable } from 'svelte/store';
import type { NodeParam } from '$lib/vessel/nodeParams';
import { nodeRows, nodeSource } from './adapters';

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
