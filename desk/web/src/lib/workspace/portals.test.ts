// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { createPortals, type SizeWatch } from './portals';

function setup() {
    const watched = new Map<HTMLElement, (w: number, h: number) => void>();
    const watch: SizeWatch = (el, cb) => {
        watched.set(el, cb);
        return () => watched.delete(el);
    };
    const portals = createPortals(watch);
    const home = document.createElement('div');
    const body = document.createElement('div');
    home.appendChild(body);
    document.body.append(home);
    const slot = () => {
        const el = document.createElement('div');
        document.body.append(el);
        return el;
    };
    const size = (el: HTMLElement, w: number, h: number) => watched.get(el)?.(w, h);
    const shown = () => get(portals.visible).get('viewer') ?? false;
    return { portals, home, body, slot, size, shown, watched };
}

// A pane's content is one element moved between its home and the slot the dock shows it in: never
// re-created (the viewer's WebGPU renderer lives in it).
describe('portals', () => {
    it('a body waits at home while no slot shows it', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        expect(t.body.parentElement).toBe(t.home);
        expect(t.shown()).toBe(false);
    });

    it('moves into its slot as the same element', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        const s = t.slot();
        t.portals.slot('viewer')(s);
        expect(s.firstElementChild).toBe(t.body);
    });

    it('the latest slot wins; its removal hands the body back to the earlier slot, then home', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        const a = t.slot(), b = t.slot();
        const offA = t.portals.slot('viewer')(a);
        const offB = t.portals.slot('viewer')(b);
        expect(t.body.parentElement).toBe(b);
        offB();
        expect(t.body.parentElement).toBe(a);
        offA();
        expect(t.body.parentElement).toBe(t.home);
    });

    it('a slot attached before its body receives it when the body arrives', () => {
        const t = setup();
        const s = t.slot();
        t.portals.slot('viewer')(s);
        t.portals.body('viewer')(t.body);
        expect(t.body.parentElement).toBe(s);
    });

    it('is visible only while its slot has a size', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        const s = t.slot();
        const off = t.portals.slot('viewer')(s);
        expect(t.shown()).toBe(false);
        t.size(s, 400, 300);
        expect(t.shown()).toBe(true);
        t.size(s, 0, 0);
        expect(t.shown()).toBe(false);
        t.size(s, 400, 300);
        off();
        expect(t.shown()).toBe(false);
        expect(t.watched.has(s)).toBe(false);
    });

    it("a body's teardown sends it home (a re-run attachment finds its home again)", () => {
        const t = setup();
        const off = t.portals.body('viewer')(t.body);
        const s = t.slot();
        t.portals.slot('viewer')(s);
        off();
        expect(t.body.parentElement).toBe(t.home);
        t.portals.body('viewer')(t.body);
        expect(t.body.parentElement).toBe(s);
    });
});
