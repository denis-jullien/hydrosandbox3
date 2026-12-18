<!--
  SideDrawer — a panel sliding in over the workspace's right edge (under the 36 px toolbar): its title,
  ✕, its content scrolling. Non-modal: no overlay, no focus trap, the page behind stays live and usable
  (the 3D view and the plots update while a setting changes). Esc inside it closes it. Above the dock's
  floating windows (the dock is an isolated stacking context), below menus and modal sheets (z 50).
-->
<script lang="ts">
    import type { Snippet } from 'svelte';
    import { fly } from 'svelte/transition';
    import { X } from '@lucide/svelte';

    let { title, onClose, children }: { title: string; onClose: () => void; children: Snippet } = $props();

    // The focus moves in when it opens (Esc works at once, the keyboard is in it) and back to what had it
    // when it closes (a close button that goes away would drop it to the page).
    const focusIn = (el: HTMLElement) => {
        const before = document.activeElement as HTMLElement | null;
        el.focus({ preventScroll: true });
        return () => {
            if (before?.isConnected) before.focus({ preventScroll: true });
        };
    };
</script>

<!-- Esc from any element inside closes it (the drawer's own keys, like a dialog's) — except from an open
     popup's trigger (a field picker keeps focus on it: that Esc closes only the list). data-side-drawer:
     every key typed inside stays inside (no viewer shortcut, no manual input: inputMapping.isTypingTarget).
     data-keep-flyout: using it leaves the dock's edge fly-out open (the viewer in view while tuning; the
     dock's dismissal honours it, patches/@svgrid+grid+3.0.6.patch). -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<aside aria-label={title} data-side-drawer data-keep-flyout tabindex="-1" {@attach focusIn} in:fly={{ x: 48, duration: 150 }}
    class="fixed top-9 right-0 bottom-0 z-40 flex outline-none w-[400px] max-w-full flex-col border-l border-slate-200 bg-white shadow-xl sm:w-[540px]"
    onkeydown={(e) => { if (e.key === 'Escape' && !(e.target as Element).closest('[aria-expanded="true"]')) onClose(); }}>
    <header class="flex h-11 shrink-0 items-center gap-2 border-b border-slate-200 px-4">
        <h2 class="flex-1 truncate text-sm font-semibold text-slate-900">{title}</h2>
        <button type="button" aria-label="Close {title}" onclick={onClose}
            class="flex h-8 w-8 items-center justify-center rounded text-slate-600 hover:bg-slate-100 hover:text-slate-950">
            <X class="h-4 w-4" />
        </button>
    </header>
    <div class="min-h-0 flex-1 overflow-y-auto">
        {@render children()}
    </div>
</aside>
