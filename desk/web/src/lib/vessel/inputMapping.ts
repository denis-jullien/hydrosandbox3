// Pure mapping from raw keyboard / gamepad state to the manual-input frame (see manualInput.ts).
// No DOM access, so vitest drives it with plain objects; manualInputDevices.ts feeds it events.

export interface InputFrame {
    /** Speed ramp, −1..1: a speed key held past the hold delay, left stick Y, RT − LT. */
    speedAxis: number;
    /** One-step speed nudge from a key press since the last frame. */
    speedTap: -1 | 0 | 1;
    /** Analog turn, −1 (port) .. 1 (starboard), right stick X; 0 when centred. */
    turnAnalog: number;
    /** Held turn keys: −1 port, +1 starboard, 0 none / both. */
    turnKey: -1 | 0 | 1;
    /** Speed to 0 (Space, B). */
    stop: boolean;
    /** Arm / disarm (M, Start press edge). */
    toggleArm: boolean;
}

export const EMPTY_FRAME: InputFrame = {
    speedAxis: 0, speedTap: 0, turnAnalog: 0, turnKey: 0, stop: false, toggleArm: false,
};

export const KEY_HOLD_DELAY_MS = 300;
export const DEADZONE = 0.12;

const SPEED_UP = ['ArrowUp', 'KeyW'];
const SPEED_DOWN = ['ArrowDown', 'KeyS'];
const TURN_PORT = ['ArrowLeft', 'KeyQ'];
const TURN_STARBOARD = ['ArrowRight', 'KeyE'];
export const MANUAL_KEYS = new Set([
    ...SPEED_UP, ...SPEED_DOWN, ...TURN_PORT, ...TURN_STARBOARD, 'Space', 'KeyM',
]);

const sign = (up: boolean, down: boolean): -1 | 0 | 1 => (up === down ? 0 : up ? 1 : -1);

/** Held-key tracker over `event.code`s; `frame(now)` reads the axes and consumes one-shots. */
export function createKeyboardAxes() {
    const held = new Map<string, number>();              // code → time pressed, ms
    let tap: -1 | 0 | 1 = 0;
    let stop = false;
    let toggleArm = false;
    return {
        keydown(code: string, now: number, repeat = false) {
            if (repeat || held.has(code)) return;
            held.set(code, now);
            if (SPEED_UP.includes(code)) tap = 1;
            else if (SPEED_DOWN.includes(code)) tap = -1;
            else if (code === 'Space') stop = true;
            else if (code === 'KeyM') toggleArm = true;
        },
        keyup(code: string) {
            held.delete(code);
        },
        clear() {
            held.clear();
            tap = 0;
            stop = false;
            toggleArm = false;
        },
        frame(now: number): InputFrame {
            const isHeld = (codes: string[]) => codes.some((c) => held.has(c));
            const heldLong = (codes: string[]) =>
                codes.some((c) => held.has(c) && now - held.get(c)! >= KEY_HOLD_DELAY_MS);
            const out: InputFrame = {
                speedAxis: sign(heldLong(SPEED_UP), heldLong(SPEED_DOWN)),
                speedTap: tap,
                turnAnalog: 0,
                turnKey: sign(isHeld(TURN_STARBOARD), isHeld(TURN_PORT)),
                stop,
                toggleArm,
            };
            tap = 0;
            stop = false;
            toggleArm = false;
            return out;
        },
    };
}

export interface PadLike {
    axes: readonly number[];
    buttons: readonly { pressed: boolean; value: number }[];
}

/** Radial deadzone, rescaled so the deadzone edge reads 0 and full tilt 1. */
export function deadzone(x: number, y: number, dz = DEADZONE): [number, number] {
    const r = Math.hypot(x, y);
    if (r <= dz) return [0, 0];
    const k = Math.min(1, (r - dz) / (1 - dz)) / r;
    return [x * k, y * k];
}

// Standard mapping: axes 0/1 left stick, 2/3 right stick (Y down positive);
// buttons 1 B, 6 LT, 7 RT, 9 Start.
export function createGamepadAxes() {
    let prevStart = true;                                // a Start held at selection is not a press
    return {
        reset() {
            prevStart = true;
        },
        frame(p: PadLike): InputFrame {
            const [, ly] = deadzone(p.axes[0] ?? 0, p.axes[1] ?? 0);
            const [rx] = deadzone(p.axes[2] ?? 0, p.axes[3] ?? 0);
            const rawTrigger = (p.buttons[7]?.value ?? 0) - (p.buttons[6]?.value ?? 0);
            const trigger = Math.abs(rawTrigger) > DEADZONE ? rawTrigger : 0;
            const start = p.buttons[9]?.pressed ?? false;
            const out: InputFrame = {
                speedAxis: Math.max(-1, Math.min(1, trigger - ly)) || 0,
                speedTap: 0,
                turnAnalog: rx || 0,
                turnKey: 0,
                stop: p.buttons[1]?.pressed ?? false,
                toggleArm: start && !prevStart,
            };
            prevStart = start;
            return out;
        },
    };
}

export function mergeFrames(keyboard: InputFrame, pad: InputFrame): InputFrame {
    return {
        speedAxis: keyboard.speedAxis !== 0 ? keyboard.speedAxis : pad.speedAxis,
        speedTap: keyboard.speedTap,
        turnAnalog: pad.turnAnalog,
        turnKey: keyboard.turnKey,
        stop: keyboard.stop || pad.stop,
        toggleArm: keyboard.toggleArm || pad.toggleArm,
    };
}

/** Arming only while the viewer is visible — the armed state is shown only there (a gamepad's Start
 *  pressed with the plots in front would arm unseen); disarming and driving whatever is visible. */
export function armGate(f: InputFrame, viewerVisible: boolean, armed: boolean): InputFrame {
    return f.toggleArm && !viewerVisible && !armed ? { ...f, toggleArm: false } : f;
}

// An open menu or dialog, a field picker (a listbox's trigger keeps focus while its list is open, and
// types ahead) and a side drawer handle their own keys (arrows, letters, Space): they never reach the
// viewer or manual input (arrows navigating a list would steer an armed boat, an "m" would arm it).
const OWN_KEYS = '[role="menu"], [role="menuitem"], [role="listbox"], [role="dialog"], [aria-haspopup="listbox"], [data-side-drawer]';

export function isTypingTarget(el: { tagName?: string; isContentEditable?: boolean; closest?: (selector: string) => unknown } | null): boolean {
    if (!el) return false;
    return el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable === true
        || !!el.closest?.(OWN_KEYS);
}

export interface PadInfo {
    index: number;
    id: string;
    mapping: string;
    connected: boolean;
}

/** First connected standard-mapping pad (the only layout the axes above assume). A non-standard
 *  pad is never read — a raw layout's resting trigger or throttle would read as full input —
 *  but is named so the sidebar can say why it is ignored. */
export function selectPad(pads: readonly (PadInfo | null)[]): { index: number | null; label: string | null } {
    const connected = pads.filter((p): p is PadInfo => !!p && p.connected);
    const standard = connected.find((p) => p.mapping === 'standard');
    if (standard) return { index: standard.index, label: standard.id };
    if (connected[0]) return { index: null, label: `${connected[0].id} — unsupported (not standard mapping)` };
    return { index: null, label: null };
}
