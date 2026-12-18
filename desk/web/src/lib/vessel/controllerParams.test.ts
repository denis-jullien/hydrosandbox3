import { describe, expect, it } from 'vitest';
import { controllerNodesOf, setpointsOfRows } from './controllerParams';
import type { NodeParam } from './nodeParams';

describe("the controller's setpoints, from its node parameters", () => {
    it('finds the controller nodes among the listed parameters', () => {
        expect(controllerNodesOf([
            { name: '/fcs_sifly_controller.height', value: 0.2 },
            { name: '/fcs_sifly_controller.tuning.weight.height', value: 400 },
            { name: '/fcs_minipoc_controller.speed', value: 6 },
            { name: '/fcs_waves.height', value: 0.1 },
            { name: '/fcs_sifly_simulator.dt', value: 0.01 },
        ])).toEqual(['fcs_minipoc_controller', 'fcs_sifly_controller']);
    });

    it('the setpoints are its writable, un-namespaced numbers, with the ranges their descriptors give', () => {
        const row = (key: string, extra: Partial<NodeParam> = {}): NodeParam => ({
            name: `/fcs_sifly_controller.${key}`, key, kind: 'float', value: 1, min: undefined, max: undefined,
            step: undefined, readOnly: false, description: '', options: undefined, unit: '', ...extra,
        });
        const rows = [
            row('height', { value: 0.2, min: 0.05, max: 0.45, unit: 'm' }),
            row('speed', { value: 6, min: 4, max: 15 }),
            row('tuning.weight.height', { value: 400, min: 0, max: 4000 }),
            row('strategy', { kind: 'string', value: 'mpc', readOnly: true }),
            row('cache_dir', { kind: 'string', value: '/x', readOnly: true }),
        ];
        expect(setpointsOfRows('fcs_sifly_controller', rows)).toEqual([
            { name: '/fcs_sifly_controller.height', node: 'fcs_sifly_controller', key: 'height', value: 0.2, min: 0.05, max: 0.45, unit: 'm' },
            { name: '/fcs_sifly_controller.speed', node: 'fcs_sifly_controller', key: 'speed', value: 6, min: 4, max: 15, unit: '' },
        ]);
    });
});
