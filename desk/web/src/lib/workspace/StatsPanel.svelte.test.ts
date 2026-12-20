// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import type { Writable } from 'svelte/store';

// The stores that the panel reads, as plain writables; the WebGL scene is not drawn (visible=false).
vi.mock('$lib/stores/telemetry', async () => {
    const { writable } = await import('svelte/store');
    const telemetry = writable({ current: { imu_status: 2, imu_ins_status: 1 } });
    return { telemetry };
});
vi.mock('$lib/stores/graph-config', async () => {
    const { writable } = await import('svelte/store');
    const stats = { status: '*_status', speed: '', height: '', target: '', pitch: '', roll: '' };
    return { graphConfig: writable({ stats, availableFields: ['imu_status', 'imu_ins_status'] }) };
});
vi.mock('$lib/vessel/scene', async () => {
    const { writable } = await import('svelte/store');
    return { vesselScene: writable({ vessel: null }) };
});
vi.mock('$lib/components/BoatScene.svelte', () => ({ default: () => {} }));
vi.mock('$lib/vessel/controllerParams', async () => {
    const { writable } = await import('svelte/store');
    return { setpointsByKey: writable(new Map()) };
});
const { telemetry: realTelemetry } = await import('$lib/stores/telemetry');
// The mock above is a writable; the real store type has no `set`.
const telemetry = realTelemetry as unknown as Writable<{ current: Record<string, number> }>;
const { setpointsByKey: realSetpoints } = await import('$lib/vessel/controllerParams');
const setpoints = realSetpoints as unknown as Writable<Map<string, { key: string; value: number; unit: string }>>;
const StatsPanel = (await import('./StatsPanel.svelte')).default;

describe('StatsPanel', () => {
    it('the INS card gets the name and the colour of the status value (2: ACQUIRING, amber)', () => {
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(StatsPanel, { target, props: { visible: false } });
        flushSync();
        expect(target.textContent).toContain('ACQUIRING');
        expect(target.textContent).not.toContain('2.00');
        // the first card is the status card (the roll card is always amber)
        const card = () => target.querySelector('.flex-col.justify-center')!;
        expect(card().textContent).toContain('ACQUIRING');
        expect(card().querySelector('.text-amber-600')).not.toBeNull();
        telemetry.set({ current: { imu_status: 4, imu_ins_status: 1 } });
        flushSync();
        expect(target.textContent).toContain('INVALID');
        expect(card().querySelector('.text-red-600')).not.toBeNull();
        unmount(c);
        target.remove();
    });

    it('the Target card with no field shows the height setpoint of the controller, in m', () => {
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(StatsPanel, { target, props: { visible: false } });
        flushSync();
        const card = () => [...target.querySelectorAll('.flex-col.justify-center')].find((e) => e.textContent?.includes('Target'))!;
        expect(card().textContent).not.toContain('0.25');
        setpoints.set(new Map([['height', { key: 'height', value: 0.25, unit: 'm' }]]));
        flushSync();
        expect(card().textContent).toContain('0.25');
        // a setpoint in another unit is not shown as metres
        setpoints.set(new Map([['height', { key: 'height', value: 0.25, unit: 'rad' }]]));
        flushSync();
        expect(card().textContent).not.toContain('0.25');
        unmount(c);
        target.remove();
    });
});
