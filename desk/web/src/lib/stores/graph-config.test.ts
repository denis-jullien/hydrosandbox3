import { describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { graphConfig } from './graph-config';

describe('graph setup', () => {
    it("a plot's title is set, the other plots untouched", () => {
        const [first, second] = get(graphConfig).plots;
        graphConfig.setTitle(first.id, 'Flight');
        const plots = get(graphConfig).plots;
        expect(plots[0].title).toBe('Flight');
        expect(plots[1]).toEqual(second);
    });

    it('the available fields come with their readable labels (runtime only)', () => {
        graphConfig.setAvailableFields(['fcs_vn300_quaternion_xyzw_pitch'], { fcs_vn300_quaternion_xyzw_pitch: 'vn300 · pitch' });
        expect(get(graphConfig).fieldLabels).toEqual({ fcs_vn300_quaternion_xyzw_pitch: 'vn300 · pitch' });
        graphConfig.setAvailableFields([]);
        expect(get(graphConfig).fieldLabels).toEqual({});
    });
});

describe('a saved setup with the old INS card field', () => {
    it('the register field ins_status is replaced by the default status field; other cards are kept', async () => {
        const saved = { plots: [], stats: { status: 'fcs_sensors_*_ins_status', speed: 'my_speed' } };
        vi.stubGlobal('localStorage', { getItem: () => JSON.stringify(saved), setItem: () => {} });
        vi.resetModules();
        const fresh = (await import('./graph-config')).graphConfig;
        expect(get(fresh).stats.status).toBe('fcs_sensors_*_status');
        expect(get(fresh).stats.speed).toBe('my_speed');
        vi.unstubAllGlobals();
    });
});
