// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const reopened = vi.hoisted(() => [] as string[]);
vi.mock('./store', () => ({ workspace: { reopen: (id: string) => reopened.push(id) } }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const { STALE_AFTER_MS, diagnostics, levelName } = await import('$lib/sim/stores/diagnostics');
const DiagnosticsChip = (await import('./DiagnosticsChip.svelte')).default;

const TYPE = 'diagnostic_msgs/DiagnosticArray';
/** One message of a node (its hardware_id): all its statuses of now. */
const send = (node: string, ...status: [number, string][]) => fakeBridge.publish('/diagnostics', {
    header: { stamp: { sec: 1, nanosec: 0 }, frame_id: '' },
    status: status.map(([level, name]) => ({ level, name, message: 'm', hardware_id: node, values: [] })),
});
const chipOf = (target: HTMLElement) => target.querySelector<HTMLButtonElement>('[data-diagnostics-chip]');
function mountChip() {
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(DiagnosticsChip, { target, props: { panes: [] } });
    flushSync();
    return { target, done: () => { unmount(c); target.remove(); } };
}

describe('DiagnosticsChip', () => {
    beforeEach(() => fakeBridge.reset());

    it('an ERROR of /diagnostics shows a chip with the pane closed; a click opens the pane', () => {
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
        // the store watches from load: no pane and no chip subscribed it yet
        expect(fakeBridge.active()).toEqual(['/diagnostics']);
        send('hs_plant', [0, 'hs_plant: notes']);
        const { target, done } = mountChip();
        expect(chipOf(target)).toBeNull();      // all OK: no chip
        send('hs_scene', [2, 'hs_scene']);
        flushSync();
        const chip = chipOf(target)!;
        expect(chip.textContent).toContain('1 error');
        chip.click();
        expect(reopened).toEqual(['diag:diagnostics']);
        done();
    });

    it('an ERROR that the next message of its node does not have is gone: no chip', () => {
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
        const { target, done } = mountChip();
        // the plant sends one status per health kind present; a kind that clears is not in the next message
        send('hs_plant', [2, 'hs_plant: water_entry'], [0, 'hs_plant: notes'], [0, 'hs_plant: timing']);
        flushSync();
        expect(chipOf(target)!.textContent).toContain('1 error');
        send('hs_plant', [0, 'hs_plant: notes'], [0, 'hs_plant: timing']);
        flushSync();
        expect(chipOf(target)).toBeNull();
        expect(get(diagnostics).map((r) => r.name)).toEqual(['hs_plant: notes', 'hs_plant: timing']);
        done();
    });

    it('a node not heard for STALE_AFTER_MS is STALE (a grey chip); a disconnect clears every row', () => {
        vi.useFakeTimers();
        try {
            fakeBridge.setConnected(true);
            fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
            const { target, done } = mountChip();
            send('hs_scene', [2, 'hs_scene']);
            flushSync();
            expect(chipOf(target)).not.toBeNull();
            vi.advanceTimersByTime(STALE_AFTER_MS + 1000);
            flushSync();
            expect(get(diagnostics).map((r) => [r.name, levelName(r.level), levelName(r.sentLevel)])).toEqual([['hs_scene', 'STALE', 'ERROR']]);
            const chip = chipOf(target)!;
            expect(chip.textContent?.trim()).toBe('1 stale');
            expect(chip.className).toContain('bg-slate-100');
            send('hs_scene', [2, 'hs_scene']);
            expect(get(diagnostics)[0].level).toBe(2);
            fakeBridge.setConnected(false);
            expect(get(diagnostics)).toEqual([]);
            done();
        } finally {
            vi.useRealTimers();
        }
    });

    it('the chip colour is the highest of ERROR > STALE > WARN and its text gives each count', () => {
        vi.useFakeTimers();
        try {
            fakeBridge.setConnected(true);
            fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
            const { target, done } = mountChip();
            send('hs_plant', [0, 'hs_plant: notes'], [0, 'hs_plant: timing']);
            vi.advanceTimersByTime(STALE_AFTER_MS + 1000);   // the plant stops: its 2 rows turn STALE
            send('hs_scene', [1, 'hs_scene']);               // a common WARN must not hide the stale plant
            flushSync();
            let chip = chipOf(target)!;
            expect(chip.textContent?.trim()).toBe('2 stale · 1 warning');
            expect(chip.className).toContain('bg-slate-100');
            send('hs_m7_standin', [2, 'hs_m7_standin']);
            flushSync();
            chip = chipOf(target)!;
            expect(chip.textContent?.trim()).toBe('1 error · 2 stale · 1 warning');
            expect(chip.className).toContain('bg-red-50');
            done();
        } finally {
            vi.useRealTimers();
        }
    });

    it('a message of another node keeps the STALE rows of a stale node (no new objects)', () => {
        vi.useFakeTimers();
        try {
            fakeBridge.setConnected(true);
            fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
            send('hs_plant', [0, 'hs_plant: notes']);
            vi.advanceTimersByTime(STALE_AFTER_MS + 1000);
            send('hs_scene', [0, 'hs_scene']);
            const before = get(diagnostics).find((r) => r.hardwareId === 'hs_plant')!;
            send('hs_scene', [0, 'hs_scene']);
            const after = get(diagnostics).find((r) => r.hardwareId === 'hs_plant')!;
            expect(after.level).toBe(3);
            expect(after).toBe(before);
        } finally {
            vi.useRealTimers();
        }
    });
});
