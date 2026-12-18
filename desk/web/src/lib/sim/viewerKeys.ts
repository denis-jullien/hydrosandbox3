// The viewer's layer / panel shortcuts — F arrows, B vortex wake, G overlay, X exact surface, C camera (free / follow / on board), V graphics settings (a drawer), H or ?
// help — by `code` (any keyboard layout), only while the viewer is visible and
// never while typing in a field or in an open menu or dialog.
import { isTypingTarget } from '$lib/vessel/inputMapping';
import { viewerOptions } from '$lib/sim/stores/viewerOptions';
import { drawers } from '$lib/stores/drawers';

const ACTIONS: Record<string, () => void> = {
    KeyF: viewerOptions.toggleArrows,
    KeyB: viewerOptions.toggleVortices,
    KeyG: viewerOptions.cycleOverlay,
    KeyX: viewerOptions.toggleExactSurface,
    KeyC: viewerOptions.cycleCamera,
    KeyV: () => drawers.toggle('graphics'),
    KeyH: viewerOptions.toggleHelp,
};

/** Handles a viewer shortcut; true when it did (the event then prevented). */
export function viewerKey(e: KeyboardEvent, visible: boolean): boolean {
    // Not with Ctrl / ⌘ / Alt (the browser's find, bookmarks, history), nor a key already handled.
    if (!visible || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || isTypingTarget(e.target as HTMLElement | null)) return false;
    const act = ACTIONS[e.code] ?? (e.key === '?' ? viewerOptions.toggleHelp : undefined);
    if (!act) return false;
    act();
    e.preventDefault();
    return true;
}
