// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';

const vo = vi.hoisted(() => ({
    toggleArrows: vi.fn(), toggleVortices: vi.fn(), cycleOverlay: vi.fn(),
    toggleExactSurface: vi.fn(), toggleHelp: vi.fn(), cycleCamera: vi.fn(),
}));
vi.mock('$lib/sim/stores/viewerOptions', () => ({ viewerOptions: vo }));
const dr = vi.hoisted(() => ({ toggle: vi.fn() }));
vi.mock('$lib/stores/drawers', () => ({ drawers: dr }));



import { viewerKey } from './viewerKeys';

const key = (code: string, init: KeyboardEventInit = {}, target?: EventTarget) => {
    const e = new KeyboardEvent('keydown', { code, cancelable: true, ...init });
    if (target) Object.defineProperty(e, 'target', { value: target });
    return e;
};

describe('viewer shortcuts', () => {
    beforeEach(() => vi.clearAllMocks());

    it('F toggles the force arrows while the viewer is visible', () => {
        const e = key('KeyF');
        expect(viewerKey(e, true)).toBe(true);
        expect(vo.toggleArrows).toHaveBeenCalledOnce();
        expect(e.defaultPrevented).toBe(true);
    });

    it('B toggles the vortex-wake layer', () => {
        const e = key('KeyB');
        expect(viewerKey(e, true)).toBe(true);
        expect(vo.toggleVortices).toHaveBeenCalledOnce();
    });

    it('C cycles the camera: free, follow, on board', () => {
        const e = key('KeyC');
        expect(viewerKey(e, true)).toBe(true);
        expect(vo.cycleCamera).toHaveBeenCalledOnce();
    });

    it('nothing while the viewer is hidden (an inactive tab, closed, collapsed)', () => {
        const e = key('KeyF');
        expect(viewerKey(e, false)).toBe(false);
        expect(vo.toggleArrows).not.toHaveBeenCalled();
        expect(e.defaultPrevented).toBe(false);
    });

    it('nothing while typing in a field', () => {
        expect(viewerKey(key('KeyV', {}, document.createElement('input')), true)).toBe(false);
        expect(dr.toggle).not.toHaveBeenCalled();
    });

    it('never with Ctrl, ⌘ or Alt (find in page stays the browser\'s)', () => {
        for (const mod of ['ctrlKey', 'metaKey', 'altKey'] as const) {
            const e = key('KeyF', { [mod]: true });
            expect(viewerKey(e, true)).toBe(false);
            expect(e.defaultPrevented).toBe(false);
        }
        expect(vo.toggleArrows).not.toHaveBeenCalled();
    });

    it('never for a key something else already handled (an open menu)', () => {
        const e = key('KeyG');
        e.preventDefault();
        expect(viewerKey(e, true)).toBe(false);
        expect(vo.cycleOverlay).not.toHaveBeenCalled();
    });

    it('V toggles the graphics drawer', () => {
        const e = key('KeyV');
        expect(viewerKey(e, true)).toBe(true);
        expect(dr.toggle).toHaveBeenCalledWith('graphics');
    });

    it('D does nothing (the diagnostics panels open from Panels)', () => {
        const e = key('KeyD');
        expect(viewerKey(e, true)).toBe(false);
        expect(e.defaultPrevented).toBe(false);
    });

    it('H, and ? on any layout, open the help', () => {
        viewerKey(key('KeyH'), true);
        viewerKey(key('Slash', { key: '?' }), true);
        expect(vo.toggleHelp).toHaveBeenCalledTimes(2);
    });
});
