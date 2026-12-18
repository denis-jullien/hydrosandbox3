import { describe, expect, it } from 'vitest';
import {
    armGate, createGamepadAxes, createKeyboardAxes, deadzone, EMPTY_FRAME, isTypingTarget,
    KEY_HOLD_DELAY_MS, mergeFrames, selectPad, type PadLike,
} from './inputMapping';

function pad(axes: number[] = [0, 0, 0, 0], pressed: Record<number, number> = {}): PadLike {
    const buttons = Array.from({ length: 17 }, (_, i) => ({ pressed: (pressed[i] ?? 0) > 0.5, value: pressed[i] ?? 0 }));
    return { axes, buttons };
}

describe('createKeyboardAxes', () => {
    it('a speed key press is one tap, consumed by the frame; holding ramps after the hold delay', () => {
        const kb = createKeyboardAxes();
        kb.keydown('ArrowUp', 0);
        expect(kb.frame(16)).toMatchObject({ speedTap: 1, speedAxis: 0 });
        expect(kb.frame(32)).toMatchObject({ speedTap: 0, speedAxis: 0 });
        expect(kb.frame(KEY_HOLD_DELAY_MS)).toMatchObject({ speedTap: 0, speedAxis: 1 });
        kb.keyup('ArrowUp');
        expect(kb.frame(KEY_HOLD_DELAY_MS + 16).speedAxis).toBe(0);
        kb.keydown('KeyS', 1000);
        expect(kb.frame(1016).speedTap).toBe(-1);
    });

    it('ignores auto-repeat keydowns (no extra taps)', () => {
        const kb = createKeyboardAxes();
        kb.keydown('KeyW', 0);
        kb.frame(10);
        kb.keydown('KeyW', 40, true);
        kb.keydown('KeyW', 80);                          // still held → not a new press
        expect(kb.frame(90).speedTap).toBe(0);
    });

    it('turn keys are held axes; stop and arm are one-shot', () => {
        const kb = createKeyboardAxes();
        kb.keydown('ArrowRight', 0);
        expect(kb.frame(1).turnKey).toBe(1);
        kb.keydown('KeyQ', 2);
        expect(kb.frame(3).turnKey).toBe(0);             // both held cancel
        kb.keyup('ArrowRight');
        expect(kb.frame(4).turnKey).toBe(-1);
        kb.keydown('Space', 5);
        kb.keydown('KeyM', 5);
        expect(kb.frame(6)).toMatchObject({ stop: true, toggleArm: true });
        expect(kb.frame(7)).toMatchObject({ stop: false, toggleArm: false });
    });

    it('clear releases everything (window blur while a key is held)', () => {
        const kb = createKeyboardAxes();
        kb.keydown('ArrowLeft', 0);
        kb.keydown('ArrowUp', 0);
        kb.clear();
        expect(kb.frame(1000)).toEqual(EMPTY_FRAME);
    });
});

describe('gamepad', () => {
    it('deadzone zeroes drift and rescales to reach 1 at full tilt', () => {
        expect(deadzone(0.1, -0.05)).toEqual([0, 0]);
        expect(deadzone(1, 0)[0]).toBeCloseTo(1);
        expect(deadzone(0.56, 0)[0]).toBeCloseTo(0.5);
    });

    it('idle pad with drift reads nothing', () => {
        const g = createGamepadAxes();
        expect(g.frame(pad([0.05, -0.08, 0.11, 0.02], { 6: 0.05, 7: 0.1 }))).toEqual(EMPTY_FRAME);
    });

    it('left stick up / RT speeds up, right stick X turns, B stops', () => {
        const g = createGamepadAxes();
        expect(g.frame(pad([0, -1, 0, 0])).speedAxis).toBeCloseTo(1);
        expect(g.frame(pad([0, 0, 0, 0], { 7: 1 })).speedAxis).toBeCloseTo(1);
        expect(g.frame(pad([0, 0, 0, 0], { 6: 1 })).speedAxis).toBeCloseTo(-1);
        expect(g.frame(pad([0, 0, -1, 0])).turnAnalog).toBeCloseTo(-1);
        expect(g.frame(pad([0, 0, 0, 0], { 1: 1 })).stop).toBe(true);
    });

    it('Start toggles arm on the press edge only, and not if held when the pad is (re)selected', () => {
        const g = createGamepadAxes();
        g.reset();
        expect(g.frame(pad([0, 0, 0, 0], { 9: 1 })).toggleArm).toBe(false);   // held since selection
        expect(g.frame(pad()).toggleArm).toBe(false);
        expect(g.frame(pad([0, 0, 0, 0], { 9: 1 })).toggleArm).toBe(true);
        expect(g.frame(pad([0, 0, 0, 0], { 9: 1 })).toggleArm).toBe(false);
    });
});

describe('mergeFrames', () => {
    it('keyboard speed wins when non-zero; taps, turn keys and one-shots combine', () => {
        const kb = { ...EMPTY_FRAME, speedAxis: -1, speedTap: 1 as const, turnKey: 1 as const, toggleArm: true };
        const gp = { ...EMPTY_FRAME, speedAxis: 0.5, turnAnalog: -0.3, stop: true };
        expect(mergeFrames(kb, gp)).toEqual({
            speedAxis: -1, speedTap: 1, turnAnalog: -0.3, turnKey: 1, stop: true, toggleArm: true,
        });
        expect(mergeFrames(EMPTY_FRAME, gp).speedAxis).toBe(0.5);
    });
});

describe('isTypingTarget', () => {
    it('is true for inputs, textareas and contenteditable, false otherwise', () => {
        expect(isTypingTarget({ tagName: 'INPUT' })).toBe(true);
        expect(isTypingTarget({ tagName: 'TEXTAREA' })).toBe(true);
        expect(isTypingTarget({ tagName: 'DIV', isContentEditable: true })).toBe(true);
        expect(isTypingTarget({ tagName: 'CANVAS' })).toBe(false);
        expect(isTypingTarget(null)).toBe(false);
    });

    it('also a select, and anything inside an open menu or dialog (its own keys: arrows, typeahead)', () => {
        expect(isTypingTarget({ tagName: 'SELECT' })).toBe(true);
        expect(isTypingTarget({ tagName: 'DIV', closest: (s: string) => (s.includes('[role="menu"]') ? {} : null) })).toBe(true);
        expect(isTypingTarget({ tagName: 'DIV', closest: () => null })).toBe(false);
    });

    it("also a field picker (a listbox's trigger, open or not) and anything inside a side drawer", () => {
        const picker = { tagName: 'BUTTON', closest: (sel: string) => (sel.includes('[aria-haspopup="listbox"]') ? {} : null) };
        const inDrawer = { tagName: 'BUTTON', closest: (sel: string) => (sel.includes('[data-side-drawer]') ? {} : null) };
        expect(isTypingTarget(picker)).toBe(true);
        expect(isTypingTarget(inDrawer)).toBe(true);
    });
});

describe('selectPad', () => {
    it('uses only standard-mapping pads and names an unsupported one', () => {
        const raw = { index: 0, id: 'HOTAS', mapping: '', connected: true };
        const std = { index: 1, id: 'Xbox pad', mapping: 'standard', connected: true };
        const gone = { index: 2, id: 'old', mapping: 'standard', connected: false };
        expect(selectPad([null, raw, std])).toEqual({ index: 1, label: 'Xbox pad' });
        expect(selectPad([raw, gone])).toEqual({ index: null, label: 'HOTAS — unsupported (not standard mapping)' });
        expect(selectPad([])).toEqual({ index: null, label: null });
    });
});

describe('armGate', () => {
    const start = { ...EMPTY_FRAME, toggleArm: true, speedAxis: 0.5 };
    it('arming needs the viewer visible (the armed state is shown only there); driving does not', () => {
        expect(armGate(start, false, false)).toEqual({ ...start, toggleArm: false });
        expect(armGate(start, true, false)).toBe(start);
    });
    it('disarming works whatever is visible', () => {
        expect(armGate(start, false, true)).toBe(start);
    });
});
