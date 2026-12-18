// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import FlightCard from './FlightCard.svelte';

interface View { armed: boolean; speed: number; turnRate: number; source: string | null; refused: boolean }
// The manual-input store, as a minimal readable the test sets.
const m = vi.hoisted(() => {
    let value: View = { armed: false, speed: 0, turnRate: 0, source: null, refused: false };
    const subs = new Set<(v: View) => void>();
    return {
        toggleArm: vi.fn(),
        view: {
            set(v: View) { value = v; subs.forEach((f) => f(v)); },
            subscribe(f: (v: View) => void) { subs.add(f); f(value); return () => { subs.delete(f); }; },
        },
    };
});
vi.mock('$lib/vessel/manualInput', () => ({ manualInput: { subscribe: m.view.subscribe, toggleArm: m.toggleArm } }));
// The controller's setpoints (SI, with the unit their descriptors declare), as a store the test sets.
const sp = vi.hoisted(() => {
    type S = { name: string; node: string; key: string; value: number; unit: string };
    let value = new Map<string, S>();
    const subs = new Set<(v: Map<string, S>) => void>();
    return {
        set(v: Map<string, S>) { value = v; subs.forEach((f) => f(v)); },
        subscribe(f: (v: Map<string, S>) => void) { subs.add(f); f(value); return () => { subs.delete(f); }; },
    };
});
vi.mock('$lib/vessel/controllerParams', () => ({ setpointsByKey: { subscribe: sp.subscribe } }));

function render() {
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(FlightCard, { target });
    flushSync();
    const chip = () => target.querySelector('button[aria-label="Manual input"]') as HTMLButtonElement;
    return { target, chip, destroy: () => { unmount(c); target.remove(); } };
}

// Manual input in the viewer: arming from the Flight card, its state at a glance.
describe('FlightCard manual input', () => {
    it('its chip arms and disarms', () => {
        m.view.set({ armed: false, speed: 0, turnRate: 0, source: null, refused: false });
        const c = render();
        expect(c.chip().getAttribute('aria-pressed')).toBe('false');
        expect(c.chip().textContent).toContain('Manual');
        c.chip().click();
        expect(m.toggleArm).toHaveBeenCalledTimes(1);
        c.destroy();
    });

    it('armed: the chip says so and the card turns green', () => {
        m.view.set({ armed: true, speed: 6, turnRate: 0, source: null, refused: false });
        const c = render();
        expect(c.chip().getAttribute('aria-pressed')).toBe('true');
        expect(c.chip().textContent).toContain('Armed');
        expect(c.target.querySelector('[data-slot="card"]')!.className).toContain('border-emerald');
        c.destroy();
    });

    it("the turn rate reads 'ψ rate' (the monospace font drops ψ̇'s dot)", () => {
        const c = render();
        expect(c.target.textContent).toContain('ψ rate');
        c.destroy();
    });

    it('a refused arm says why; the gamepad is named on the chip', () => {
        m.view.set({ armed: false, speed: 0, turnRate: 0, source: 'Xbox Wireless Controller', refused: true });
        const c = render();
        expect(c.target.textContent).toContain('No speed setpoint yet');
        expect(c.chip().title).toContain('Xbox Wireless Controller');
        c.destroy();
    });
});

// The targets' units come from the controller (its descriptors' {"unit": ...}); radians shown as degrees.
describe('FlightCard targets', () => {
    const setpoint = (key: string, value: number, unit: string) => [key, { name: `/c.${key}`, node: 'c', key, value, unit }] as const;
    it('a target in the unit its node declares, radians in degrees', () => {
        sp.set(new Map([setpoint('turn_rate', Math.PI / 4, 'rad/s'), setpoint('speed', 6, 'm/s')]));
        const c = render();
        expect(c.target.textContent).toContain('→ 45.0');
        expect(c.target.textContent).toContain('→ 6.00');
        expect(c.target.textContent).toContain('°/s');
        c.destroy();
    });
    it('a target whose unit is not the row\'s (or none) is not shown against it', () => {
        sp.set(new Map([setpoint('height', 300, 'mm'), setpoint('speed', 6, '')]));
        const c = render();
        expect(c.target.textContent).not.toContain('→ 300');
        expect(c.target.textContent).not.toContain('→ 6.00');
        c.destroy();
        sp.set(new Map());
    });
});

