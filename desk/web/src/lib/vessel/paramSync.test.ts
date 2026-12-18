import { describe, expect, it, vi } from 'vitest';
import { createThrottledWriter, mergeListed, relistWhileEmpty } from './paramSync';

describe('relistWhileEmpty', () => {
    it('re-requests every period while connected with no setpoints, and only then', () => {
        vi.useFakeTimers();
        const request = vi.fn();
        const relist = relistWhileEmpty(request, 2000);
        relist.update(true, true);
        relist.update(true, true);                          // no second timer
        vi.advanceTimersByTime(4000);
        expect(request).toHaveBeenCalledTimes(2);
        relist.update(true, false);                         // the controller's setpoints arrived
        vi.advanceTimersByTime(4000);
        expect(request).toHaveBeenCalledTimes(2);
        relist.update(true, true);
        vi.advanceTimersByTime(2000);
        expect(request).toHaveBeenCalledTimes(3);
        relist.update(false, true);                         // disconnected
        vi.advanceTimersByTime(4000);
        expect(request).toHaveBeenCalledTimes(3);
        relist.update(true, true);
        relist.stop();
        vi.advanceTimersByTime(4000);
        expect(request).toHaveBeenCalledTimes(3);
        vi.useRealTimers();
    });
});

describe('createThrottledWriter', () => {
    it('sends the first write at once and coalesces a burst to the latest value per name', () => {
        vi.useFakeTimers();
        const send = vi.fn();
        const relist = vi.fn();
        const w = createThrottledWriter(send, relist, 100, 500);
        w.write('a', 1);
        expect(send).toHaveBeenLastCalledWith([{ name: 'a', value: 1 }]);
        w.write('a', 2);
        w.write('b', 5);
        w.write('a', 3);
        expect(send).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(100);
        expect(send).toHaveBeenCalledTimes(2);
        expect(send).toHaveBeenLastCalledWith([{ name: 'a', value: 3 }, { name: 'b', value: 5 }]);
        vi.advanceTimersByTime(100);
        expect(send).toHaveBeenCalledTimes(2);          // nothing pending → nothing sent
        w.dispose();
        vi.useRealTimers();
    });

    it('re-lists once, relistDelay after the last send of a burst', () => {
        vi.useFakeTimers();
        const send = vi.fn();
        const relist = vi.fn();
        const w = createThrottledWriter(send, relist, 100, 500);
        for (let i = 0; i < 10; i++) {                  // sends at t = 0, 100, …, 900
            w.write('a', i);
            vi.advanceTimersByTime(100);
        }
        expect(send).toHaveBeenCalledTimes(10);
        vi.advanceTimersByTime(399);                    // t = 1399
        expect(relist).not.toHaveBeenCalled();
        vi.advanceTimersByTime(1);                      // t = 1400 = 900 + 500
        expect(relist).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(5000);
        expect(relist).toHaveBeenCalledTimes(1);
        vi.useRealTimers();
    });

    it('dispose drops pending writes and the re-list', () => {
        vi.useFakeTimers();
        const send = vi.fn();
        const relist = vi.fn();
        const w = createThrottledWriter(send, relist, 100, 500);
        w.write('a', 1);
        w.write('a', 2);
        w.dispose();
        vi.advanceTimersByTime(5000);
        expect(send).toHaveBeenCalledTimes(1);
        expect(relist).not.toHaveBeenCalled();
        vi.useRealTimers();
    });
});

describe('mergeListed', () => {
    const sp = (key: string, value: number) =>
        ({ name: `/fcs_m_controller.${key}`, node: 'fcs_m_controller', key, value });

    it('keeps local values written after the answered list request, takes the list otherwise', () => {
        const listed = [sp('speed', 6.1), sp('height', 0.2)];
        const local = [sp('speed', 6.5), sp('height', 0.1)];
        const writtenAt = new Map([['/fcs_m_controller.speed', 5], ['/fcs_m_controller.height', 2]]);
        expect(mergeListed(listed, local, writtenAt, 3)).toEqual([sp('speed', 6.5), sp('height', 0.2)]);
    });

    it('takes listed setpoints that have no local counterpart', () => {
        expect(mergeListed([sp('roll', 0)], [], new Map([['/fcs_m_controller.roll', 9]]), 1))
            .toEqual([sp('roll', 0)]);
    });
});
