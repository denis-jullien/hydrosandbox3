// Manual speed / turn-rate input. The core is pure: advanced once per animation frame with the
// merged InputFrame, it emits the controller's `speed` and `turn_rate` setpoints (SI) only while
// armed and only when they change — speed as cruise control (taps step, holds ramp, release
// holds), turn rate spring-returning to 0. The store wires it to the controller setpoints and
// disarms when ROS drops or the setpoints disappear; manualInputDevices.ts feeds it frames.

import { get, writable, type Readable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import { setpointsByKey, setSetpoint, type Setpoint } from './controllerParams';
import type { InputFrame } from './inputMapping';

export const SPEED_STEP = 0.1;       // m/s per tap
export const SPEED_RAMP = 1.0;       // m/s per s at full axis
export const TURN_KEY_RISE = 3;      // turn-axis units per s toward ±1 while a turn key is held
export const TURN_KEY_FALL = 6;      // back toward 0 on release

export interface ManualInputState {
    armed: boolean;
    /** m/s */
    speed: number;
    /** rad/s */
    turnRate: number;
}

export type ManualSetpoint = 'speed' | 'turn_rate';

const DEG = Math.PI / 180;
/** The turn authority without a turn_rate range from the controller, rad/s. */
export const DEFAULT_TURN_MAX = 30 * DEG;

/** What manual input stays within: the speed range (m/s) and the turn rate either way (rad/s). */
export interface ManualLimits {
    speed: [number, number];
    turnMax: number;
}

/** The limits from the setpoints' ranges (their ROS descriptors), where the controller gives them. */
export function limitsOf(setpoints: Map<string, Setpoint>): ManualLimits {
    const speed = setpoints.get('speed');
    const turn = setpoints.get('turn_rate');
    return {
        speed: [speed?.min ?? 0, speed?.max ?? Infinity],
        turnMax: turn?.max ?? DEFAULT_TURN_MAX,
    };
}

const round = (v: number) => Math.round(v * 1000) / 1000;

function approach(v: number, target: number, maxStep: number): number {
    return v < target ? Math.min(target, v + maxStep) : Math.max(target, v - maxStep);
}

export function createManualInput(emit: (key: ManualSetpoint, si: number) => void, limits: () => ManualLimits) {
    let armed = false;
    let speed = 0;
    let turnRate = 0;
    let keyTurn = 0;
    let sentSpeed: number | null = null;
    let sentTurn: number | null = null;

    return {
        state: (): ManualInputState => ({ armed, speed, turnRate }),

        /** Arms from the controller's current speed; refused (false) while it is unknown. */
        arm(currentSpeed: number | undefined): boolean {
            if (armed) return true;
            if (currentSpeed === undefined || !Number.isFinite(currentSpeed)) return false;
            armed = true;
            speed = currentSpeed;
            turnRate = 0;
            keyTurn = 0;
            sentSpeed = round(currentSpeed);
            sentTurn = null;                             // turn_rate 0 goes out on the first tick
            return true;
        },

        /** Zeroes turn_rate once; speed stays where it is. */
        disarm() {
            if (!armed) return;
            armed = false;
            turnRate = 0;
            keyTurn = 0;
            sentSpeed = sentTurn = null;
            emit('turn_rate', 0);
        },

        /** Follows a speed setpoint written elsewhere (the sidebar's parameters) while armed, without emitting. */
        syncSpeed(si: number) {
            if (!armed || round(si) === sentSpeed) return;
            speed = si;
            sentSpeed = round(si);
        },

        tick(dt: number, f: InputFrame) {
            if (!armed) return;
            const { speed: [speedMin, speedMax], turnMax } = limits();
            speed = f.stop ? speedMin : speed + f.speedTap * SPEED_STEP + f.speedAxis * SPEED_RAMP * dt;
            speed = Math.min(speedMax, Math.max(speedMin, speed));
            keyTurn = approach(keyTurn, f.turnKey, (f.turnKey !== 0 ? TURN_KEY_RISE : TURN_KEY_FALL) * dt);
            turnRate = (f.turnAnalog !== 0 ? f.turnAnalog : keyTurn) * turnMax;
            const s = round(speed);
            const t = round(turnRate);
            if (s !== sentSpeed) {
                sentSpeed = s;
                emit('speed', s);
            }
            if (t !== sentTurn) {
                sentTurn = t;
                emit('turn_rate', t);
            }
        },
    };
}

export interface ManualInputView extends ManualInputState {
    /** Active gamepad id, null when none (the keyboard is always available). */
    source: string | null;
    /** Last arm attempt was refused (no speed setpoint listed yet). */
    refused: boolean;
}

export interface ManualInputDeps {
    setpoints: Readable<Map<string, Setpoint>>;
    write: (name: string, si: number) => void;
    connection: Readable<{ connected: boolean }>;
}

export function createManualInputStore(deps: ManualInputDeps) {
    const view = writable<ManualInputView>({ armed: false, speed: 0, turnRate: 0, source: null, refused: false });
    const core = createManualInput((key, si) => {
        const s = get(deps.setpoints).get(key);
        if (s) deps.write(s.name, si);
    }, () => limitsOf(get(deps.setpoints)));
    const publish = (extra: Partial<ManualInputView> = {}) => {
        const next = { ...core.state(), ...extra };
        const cur = get(view);
        if (Object.entries(next).some(([k, v]) => cur[k as keyof ManualInputView] !== v)) {
            view.update((v) => ({ ...v, ...next }));
        }
    };
    const arm = () => {
        const ok = core.arm(get(deps.setpoints).get('speed')?.value);
        publish({ refused: !ok });
    };
    const disarm = () => {
        core.disarm();
        publish();
    };
    const toggleArm = () => (core.state().armed ? disarm() : arm());
    // Disarmed by ROS / setpoint loss: disarm's turn_rate 0 may never have reached the controller
    // (socket gone), so it is re-sent once the controller is listed again, if still turning.
    let pendingTurnZero = false;
    const disarmLost = () => {
        if (core.state().armed) pendingTurnZero = true;
        disarm();
    };

    return {
        subscribe: view.subscribe,
        arm,
        disarm,
        toggleArm,
        tick(dt: number, f: InputFrame) {
            if (f.toggleArm) toggleArm();
            core.tick(dt, f);
            publish();
        },
        setSource(source: string | null) {
            publish({ source });
        },
        /** Auto-disarm on ROS loss / setpoints gone, speed follow; the returned stop also disarms. */
        start(): () => void {
            const offSetpoints = deps.setpoints.subscribe((map) => {
                const turn = map.get('turn_rate');
                if (pendingTurnZero && turn && get(deps.connection).connected) {
                    pendingTurnZero = false;
                    if (turn.value !== 0) deps.write(turn.name, 0);
                }
                const speed = map.get('speed');
                if (!speed) disarmLost();
                else core.syncSpeed(speed.value);
                publish();
            });
            const offRos = deps.connection.subscribe((state) => {
                if (!state.connected) disarmLost();
            });
            return () => {
                offSetpoints();
                offRos();
                disarm();
            };
        },
    };
}

export const manualInput = createManualInputStore({
    setpoints: setpointsByKey, write: setSetpoint, connection: rosConnection,
});
