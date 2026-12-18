<!--
  TabMenu — a tab's right-click menu, at the pointer: Maximize / Restore (its group), Float, Auto-hide (the
  tab), Close, and Close others when the group has more panes; a tab outside the tiled area (a floating
  window's, an edge fly-out's) only Close and Close others. In the app's menu style (the toolbar's menus).
-->
<script lang="ts">
    import { DropdownMenu } from 'bits-ui';

    interface Menu { paneId: string; tabsId: string; x: number; y: number }
    interface Actions {
        maximize(tabsId: string): void;
        float(paneId: string): void;
        autoHide(paneId: string): void;
        close(paneId: string): void;
    }
    let { menu, maximized, company, tiled = true, actions, onClose }: {
        menu: Menu | null;
        /** Whether the tab's group is the maximized one. */
        maximized: boolean;
        /** Whether the tab is in the tiled area (else: Close and Close others only). */
        tiled?: boolean;
        /** The group's other panes (Close others). */
        company: string[];
        actions: Actions;
        onClose: () => void;
    } = $props();

    // A zero-size box at the pointer for the menu to open from; its point captured (the menu re-positions
    // while it closes, the prop already null).
    const pointAt = (x: number, y: number) => ({ getBoundingClientRect: () => new DOMRect(x, y, 0, 0) });
    const anchor = $derived(menu ? pointAt(menu.x, menu.y) : null);
    const run = (act: () => void) => {
        act();
        onClose();
    };
    const menuClass = 'z-50 min-w-40 rounded-md border border-slate-200 bg-white p-1 text-sm text-slate-900 shadow-md';
    const itemClass = 'flex h-8 cursor-default items-center gap-2 rounded px-2 outline-none select-none data-[highlighted]:bg-slate-100';
</script>

<DropdownMenu.Root open={menu !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
    <DropdownMenu.Portal>
        <DropdownMenu.Content customAnchor={anchor} class={menuClass} align="start" side="bottom" sideOffset={2}>
            {#if menu}
                {@const m = menu}
                {#if tiled}
                    <DropdownMenu.Item class={itemClass} onSelect={() => run(() => actions.maximize(m.tabsId))}>{maximized ? 'Restore' : 'Maximize'}</DropdownMenu.Item>
                    <DropdownMenu.Item class={itemClass} onSelect={() => run(() => actions.float(m.paneId))}>Float</DropdownMenu.Item>
                    <DropdownMenu.Item class={itemClass} onSelect={() => run(() => actions.autoHide(m.paneId))}>Auto-hide</DropdownMenu.Item>
                    <DropdownMenu.Separator class="my-1 h-px bg-slate-200" />
                {/if}
                <DropdownMenu.Item class={itemClass} onSelect={() => run(() => actions.close(m.paneId))}>Close</DropdownMenu.Item>
                {#if company.length}
                    <DropdownMenu.Item class={itemClass} onSelect={() => run(() => company.forEach((id) => actions.close(id)))}>Close others</DropdownMenu.Item>
                {/if}
            {/if}
        </DropdownMenu.Content>
    </DropdownMenu.Portal>
</DropdownMenu.Root>
