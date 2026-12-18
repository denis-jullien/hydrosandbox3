// Workspace panels mounted once and moved, never re-created: the dock library renders a pane's
// snippet inside its tab group, so a drag, a float, an auto-hide or a maximize would rebuild it (the
// viewer's WebGPU renderer too). Each panel's body lives in its home (a hidden parking area) and is
// appended into the slot the dock renders for its pane — the latest one, if several — or goes home
// when none is left. A pane is visible while its slot has a size (an inactive tab, a closed or
// collapsed pane has no slot, or none with a size). Each id's attachments are the same function every
// time (Svelte re-runs an attachment whose function changed: a renamed tab would send its panel home
// and back).
import { writable, type Readable } from 'svelte/store';

/** Watches an element's size; returns the stop. */
export type SizeWatch = (el: HTMLElement, onSize: (width: number, height: number) => void) => () => void;

export const resizeWatch: SizeWatch = (el, onSize) => {
    const ro = new ResizeObserver(([e]) => onSize(e.contentRect.width, e.contentRect.height));
    ro.observe(el);
    return () => ro.disconnect();
};

export interface Portals {
    /** The panel's body (its parent at attach time is its home). */
    body(id: string): (el: HTMLElement) => () => void;
    /** Where the dock shows the pane. */
    slot(id: string): (el: HTMLElement) => () => void;
    /** Pane id → shown with a size. */
    visible: Readable<ReadonlyMap<string, boolean>>;
}

interface Slot { el: HTMLElement; sized: boolean; stop: () => void }

export function createPortals(watch: SizeWatch = resizeWatch): Portals {
    const bodies = new Map<string, { el: HTMLElement; home: HTMLElement }>();
    const slots = new Map<string, Slot[]>();
    let shown = new Map<string, boolean>();
    const visible = writable<ReadonlyMap<string, boolean>>(shown);

    function place(id: string): void {
        const top = slots.get(id)?.at(-1);
        const b = bodies.get(id);
        if (b) {
            const target = top?.el ?? b.home;
            if (b.el.parentElement !== target) target.appendChild(b.el);
        }
        const now = !!top?.sized;
        if ((shown.get(id) ?? false) !== now) {
            shown = new Map(shown).set(id, now);
            visible.set(shown);
        }
    }

    const bodyAttachments = new Map<string, (el: HTMLElement) => () => void>();
    const slotAttachments = new Map<string, (el: HTMLElement) => () => void>();
    const once = (cache: Map<string, (el: HTMLElement) => () => void>, id: string, make: (id: string) => (el: HTMLElement) => () => void) => {
        let a = cache.get(id);
        if (!a) cache.set(id, (a = make(id)));
        return a;
    };

    const body = (id: string) => (el: HTMLElement) => {
        const home = el.parentElement as HTMLElement;
        bodies.set(id, { el, home });
        place(id);
        return () => {
            if (bodies.get(id)?.el !== el) return;
            bodies.delete(id);
            if (el.parentElement !== home) home.appendChild(el);
        };
    };
    const slot = (id: string) => (el: HTMLElement) => {
        const entry: Slot = { el, sized: false, stop: () => {} };
        slots.set(id, [...(slots.get(id) ?? []), entry]);
        entry.stop = watch(el, (w, h) => {
            entry.sized = w > 0 && h > 0;
            place(id);
        });
        place(id);
        return () => {
            entry.stop();
            slots.set(id, (slots.get(id) ?? []).filter((s) => s !== entry));
            place(id);
        };
    };

    return {
        body: (id) => once(bodyAttachments, id, body),
        slot: (id) => once(slotAttachments, id, slot),
        visible,
    };
}
