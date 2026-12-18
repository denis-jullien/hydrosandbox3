// Browser wiring for manual input: keyboard listeners, the first standard-mapping gamepad polled
// once per animation frame, and the frame loop feeding `manualInput`. Leaving the window disarms.
// Started by the viewer panel; its keys only while the viewer is visible (keysActive: held keys are
// released when it hides — the gamepad keeps working); the returned function stops everything and disarms.

import {
    armGate, createGamepadAxes, createKeyboardAxes, EMPTY_FRAME, isTypingTarget, MANUAL_KEYS, mergeFrames, selectPad,
} from './inputMapping';
import { get, type Readable } from 'svelte/store';
import { manualInput } from './manualInput';

export function startManualInputDevices(opts: { keysActive?: Readable<boolean> } = {}): () => void {
    const keyboard = createKeyboardAxes();
    const gamepad = createGamepadAxes();
    const stopStore = manualInput.start();
    let padIndex: number | null = null;

    const pickPad = () => {
        const { index, label } = selectPad(navigator.getGamepads?.() ?? []);
        padIndex = index;
        gamepad.reset();
        manualInput.setSource(label);
    };

    const onKeyDown = (e: KeyboardEvent) => {
        if (!MANUAL_KEYS.has(e.code) || e.ctrlKey || e.metaKey || e.altKey || (opts.keysActive && !get(opts.keysActive))) return;
        if (isTypingTarget(e.target as HTMLElement | null)) return;
        keyboard.keydown(e.code, performance.now(), e.repeat);
        // Always swallowed: Space would otherwise toggle a focused arm switch, arrows scroll.
        e.preventDefault();
    };
    const onKeyUp = (e: KeyboardEvent) => keyboard.keyup(e.code);
    // In the background rAF (and so tick) stops: a held turn would stay commanded. Leaving the
    // window ends manual control — disarm writes turn_rate 0 at once.
    const leave = () => {
        keyboard.clear();
        manualInput.disarm();
    };
    const onBlur = leave;
    const onVisibility = () => {
        if (document.hidden) leave();
    };
    const onPadConnected = () => {
        if (padIndex === null) pickPad();
    };
    const onPadDisconnected = (e: GamepadEvent) => {
        if (e.gamepad.index !== padIndex) return;
        manualInput.disarm();
        pickPad();
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    window.addEventListener('blur', onBlur);
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('gamepadconnected', onPadConnected);
    window.addEventListener('gamepaddisconnected', onPadDisconnected);
    pickPad();
    // The viewer hidden: the keys it held let go (a held turn would stay commanded).
    const stopKeysActive = opts.keysActive?.subscribe((active) => {
        if (!active) keyboard.clear();
    });

    let last = performance.now();
    let raf = requestAnimationFrame(function loop(now: number) {
        const dt = Math.min(0.1, Math.max(0, (now - last) / 1000));
        last = now;
        const pad = padIndex !== null ? navigator.getGamepads?.()[padIndex] ?? null : null;
        const frame = mergeFrames(keyboard.frame(now), pad ? gamepad.frame(pad) : EMPTY_FRAME);
        manualInput.tick(dt, armGate(frame, !opts.keysActive || get(opts.keysActive), get(manualInput).armed));
        raf = requestAnimationFrame(loop);
    });

    return () => {
        cancelAnimationFrame(raf);
        window.removeEventListener('keydown', onKeyDown);
        window.removeEventListener('keyup', onKeyUp);
        window.removeEventListener('blur', onBlur);
        document.removeEventListener('visibilitychange', onVisibility);
        window.removeEventListener('gamepadconnected', onPadConnected);
        window.removeEventListener('gamepaddisconnected', onPadDisconnected);
        stopKeysActive?.();
        manualInput.setSource(null);
        stopStore();
    };
}
