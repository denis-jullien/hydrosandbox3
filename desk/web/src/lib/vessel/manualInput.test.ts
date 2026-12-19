import { describe, expect, it, vi } from 'vitest';
import { get, writable } from 'svelte/store';
import type { Setpoint } from './controllerParams';
import { EMPTY_FRAME, type InputFrame } from './inputMapping';
import { createManualInput, createManualInputStore, SPEED_RAMP, SPEED_STEP } from './manualInput';

const DEG = Math.PI / 180;
const frame = (f: Partial<InputFrame>): InputFrame => ({ ...EMPTY_FRAME, ...f });

const LIMITS = { speed: [0, 15] as [number, number], turnMax: 30 * DEG };

function setup(limits = LIMITS) {
    const emit = vi.fn();
    return { emit, m: createManualInput(emit, () => limits) };
}

describe('createManualInput', () => {
    it('does nothing while disarmed', () => {
        const { emit, m } = setup();
        m.tick(0.1, frame({ speedTap: 1, turnKey: 1 }));
        expect(emit).not.toHaveBeenCalled();
        expect(m.state().armed).toBe(false);
    });

    it('refuses to arm while the speed setpoint is unknown, and emits nothing', () => {
        const { emit, m } = setup();
        expect(m.arm(undefined)).toBe(false);
        m.tick(0.1, frame({ speedTap: 1 }));
        expect(emit).not.toHaveBeenCalled();
    });

    it('arms from the current speed; first tick zeroes turn_rate only', () => {
        const { emit, m } = setup();
        expect(m.arm(6)).toBe(true);
        m.tick(0.016, EMPTY_FRAME);
        expect(emit.mock.calls).toEqual([['turn_rate', 0]]);
    });

    it('taps step the speed, holds ramp it, releases hold it, clamped to 0..15 m/s', () => {
        const { emit, m } = setup();
        m.arm(6);
        m.tick(0.016, frame({ speedTap: 1 }));
        expect(emit).toHaveBeenCalledWith('speed', 6 + SPEED_STEP);     // turn_rate 0 follows on this first tick
        m.tick(0.5, frame({ speedAxis: 1 }));
        expect(m.state().speed).toBeCloseTo(6 + SPEED_STEP + 0.5 * SPEED_RAMP);
        const calls = emit.mock.calls.length;
        m.tick(0.5, EMPTY_FRAME);
        expect(emit.mock.calls.length).toBe(calls);      // unchanged → nothing emitted
        m.tick(100, frame({ speedAxis: 1 }));
        expect(m.state().speed).toBe(15);
        m.tick(0.016, frame({ stop: true }));
        expect(emit).toHaveBeenLastCalledWith('speed', 0);
        m.tick(0.016, frame({ speedTap: -1 }));
        expect(m.state().speed).toBe(0);
    });

    it("clamps to the limits it is given (the setpoints' ranges): a stop holds the lowest speed", () => {
        const { emit, m } = setup({ speed: [4, 15], turnMax: 20 * DEG });
        m.arm(6);
        m.tick(0.016, frame({ stop: true }));
        expect(emit).toHaveBeenCalledWith('speed', 4);
        m.tick(10, frame({ turnKey: 1 }));
        expect(m.state().turnRate).toBeCloseTo(20 * DEG);
    });

    it('turn keys ramp toward ±30 °/s and spring back to 0 on release; stick is proportional', () => {
        const { m } = setup();
        m.arm(6);
        m.tick(0.1, frame({ turnKey: 1 }));
        expect(m.state().turnRate).toBeCloseTo(0.3 * 30 * DEG);
        m.tick(1, frame({ turnKey: 1 }));
        expect(m.state().turnRate).toBeCloseTo(30 * DEG);
        m.tick(0.1, EMPTY_FRAME);
        expect(m.state().turnRate).toBeCloseTo(0.4 * 30 * DEG);
        m.tick(1, EMPTY_FRAME);
        expect(m.state().turnRate).toBe(0);
        m.tick(0.016, frame({ turnAnalog: -0.5 }));
        expect(m.state().turnRate).toBeCloseTo(-15 * DEG);
    });

    it('disarm zeroes turn_rate once and leaves speed alone', () => {
        const { emit, m } = setup();
        m.arm(6);
        m.tick(0.5, frame({ turnKey: 1 }));
        emit.mockClear();
        m.disarm();
        m.disarm();
        expect(emit.mock.calls).toEqual([['turn_rate', 0]]);
        m.tick(0.1, frame({ speedTap: 1 }));
        expect(emit.mock.calls.length).toBe(1);
    });

    it('follows a speed written elsewhere while armed, without emitting it back', () => {
        const { emit, m } = setup();
        m.arm(6);
        m.tick(0.016, EMPTY_FRAME);
        emit.mockClear();
        m.syncSpeed(8);
        expect(emit).not.toHaveBeenCalled();
        m.tick(0.016, frame({ speedTap: 1 }));
        expect(emit).toHaveBeenLastCalledWith('speed', 8.1);
    });
});

describe('createManualInputStore', () => {
    const sp = (key: string, value: number): Setpoint => ({ name: `/c.${key}`, node: 'c', key, value, unit: '' });
    const listed = (turn: number) => new Map([['speed', sp('speed', 6)], ['turn_rate', sp('turn_rate', turn)]]);

    function rig() {
        const setpoints = writable(listed(0));
        const connection = writable({ connected: true });
        // The socket is gone while disconnected: writes then reach nobody.
        const controller = { turn: 0 };
        const write = vi.fn((name: string, value: number) => {
            if (get(connection).connected && name === '/c.turn_rate') controller.turn = value;
        });
        const store = createManualInputStore({ setpoints, write, connection });
        return { setpoints, connection, controller, write, store };
    }

    it('manual input is off with no controller node: arm is refused and nothing is written', () => {
        const setpoints = writable(new Map<string, Setpoint>());
        const connection = writable({ connected: true });
        const write = vi.fn();
        const store = createManualInputStore({ setpoints, write, connection });
        const off = store.start();
        store.arm();
        expect(get(store).armed).toBe(false);
        // The page shows the reason from this flag (FlightCard: "No speed setpoint yet").
        expect(get(store).refused).toBe(true);
        store.tick(0.1, frame({ speedTap: 1, turnKey: 1 }));
        expect(get(store).armed).toBe(false);
        expect(write).not.toHaveBeenCalled();
        off();
    });

    it('zeroes a turn_rate left behind by a ROS drop once the controller is listed again', () => {
        const { setpoints, connection, controller, write, store } = rig();
        const stop = store.start();
        store.arm();
        store.tick(1, frame({ turnAnalog: 1 }));
        expect(controller.turn).toBeCloseTo(30 * DEG, 3);
        connection.set({ connected: false });            // disarm's zero is lost with the socket
        setpoints.set(new Map());
        expect(get(store).armed).toBe(false);
        connection.set({ connected: true });
        setpoints.set(listed(controller.turn));          // controller still turning
        expect(controller.turn).toBe(0);
        write.mockClear();
        setpoints.set(listed(0.1));                      // later changes elsewhere are left alone
        expect(write).not.toHaveBeenCalled();
        stop();
    });

    it('does not write when the controller reappears already straight', () => {
        const { setpoints, connection, write, store } = rig();
        const stop = store.start();
        store.arm();
        store.tick(0.016, EMPTY_FRAME);
        connection.set({ connected: false });
        setpoints.set(new Map());
        connection.set({ connected: true });
        write.mockClear();
        setpoints.set(listed(0));
        expect(write).not.toHaveBeenCalled();
        stop();
    });
    it("takes its limits from the listed setpoints' ranges", () => {
        const { setpoints, store, write } = rig();
        setpoints.set(new Map([
            ['speed', { ...sp('speed', 6), min: 4, max: 15 }],
            ['turn_rate', { ...sp('turn_rate', 0), min: -20 * DEG, max: 20 * DEG }],
        ]));
        const stop = store.start();
        store.arm();
        store.tick(0.016, frame({ stop: true }));
        expect(write).toHaveBeenCalledWith('/c.speed', 4);
        store.tick(1, frame({ turnAnalog: 1 }));
        expect(get(store).turnRate).toBeCloseTo(20 * DEG);
        stop();
    });
});
