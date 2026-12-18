// The workspace's side drawers (SideDrawer): Configure Graphs ('graphs', at a plot from its panel's ⚙)
// or the graphics settings ('graphics') — one at a time.
import { writable } from 'svelte/store';

export type DrawerKind = 'graphs' | 'graphics';
export interface DrawersState { open: DrawerKind | null; plotId: number | null }

function createDrawers() {
    const { subscribe, set, update } = writable<DrawersState>({ open: null, plotId: null });
    return {
        subscribe,
        open: (kind: DrawerKind, plotId: number | null = null) => set({ open: kind, plotId }),
        close: () => set({ open: null, plotId: null }),
        toggle: (kind: DrawerKind) => update((s) => (s.open === kind ? { open: null, plotId: null } : { open: kind, plotId: null })),
    };
}

export const drawers = createDrawers();
