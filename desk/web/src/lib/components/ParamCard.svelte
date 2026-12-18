<!--
  ParamCard — one parameter source (params/source TrackedSource), as the sidebar's cards: a card for
  the source with its namespaces as small, collapsible labels, or (perGroup) a card per group — the
  simulator's groups, CANopen's objects — collapsible by its title. Text and read-only rows under each
  card's "more"; the sidebar filter applied (every group open while filtering). Hidden while nothing
  matches.
-->
<script lang="ts">
    import { fromStore } from 'svelte/store';
    import type { TrackedRow, TrackedSource } from '$lib/params/source';
    import { collapsedGroups, groupRows, matchesFilter, paramFilter, splitMore } from '$lib/params/view';
    import ParamControl from './ParamControl.svelte';
    import { SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarMenu, SidebarMenuItem } from '$lib/components/ui/sidebar';
    import { Separator } from '$lib/components/ui/separator';

    let { source, perGroup = false }: { source: TrackedSource; perGroup?: boolean } = $props();
    const rows = $derived(fromStore(source.rows));
    let moreOpen = $state<Record<string, boolean>>({});

    const filtering = $derived($paramFilter.trim() !== '');
    const visible = $derived(rows.current.filter((r) => matchesFilter(r, $paramFilter)));
    const cards = $derived(
        perGroup
            ? groupRows(visible, { sorted: false }).map((g) => ({ key: `${source.id}/${g.group}`, title: g.group || source.title, rows: g.rows }))
            : visible.length > 0 ? [{ key: source.id, title: source.title, rows: visible }] : [],
    );
    const groupClass = 'mt-1 flex w-full items-center gap-1 py-1 text-left text-[10px] font-semibold uppercase tracking-wider text-slate-400';
</script>

{#snippet control(row: TrackedRow)}
    <SidebarMenuItem>
        <ParamControl {row} onSet={(v) => source.set(row.name, v)} />
    </SidebarMenuItem>
{/snippet}

{#each cards as card (card.key)}
    {@const split = splitMore(card.rows)}
    {@const collapsed = perGroup && !filtering && $collapsedGroups.has(card.key)}
    <SidebarGroup>
        <SidebarGroupLabel class="text-xs font-bold uppercase tracking-wider text-blue-600">
            {#if perGroup}
                <button type="button" class="flex h-full w-full items-center gap-1 text-left uppercase"
                    aria-expanded={!collapsed} onclick={() => collapsedGroups.toggle(card.key)}>
                    <span class="flex-1 truncate">{card.title}</span><span class="text-slate-400">{collapsed ? '▸' : '▾'}</span>
                </button>
            {:else}
                {card.title}
            {/if}
        </SidebarGroupLabel>
        {#if !collapsed}
            <SidebarGroupContent class="px-2">
                <SidebarMenu>
                    {#if perGroup}
                        {#each split.main as row (row.name)}
                            {@render control(row)}
                        {/each}
                    {:else}
                        {#each groupRows(split.main) as g (g.group)}
                            {@const key = `${source.id}/${g.group}`}
                            {@const shut = !filtering && $collapsedGroups.has(key)}
                            {#if g.group}
                                <button type="button" class={groupClass} aria-expanded={!shut} onclick={() => collapsedGroups.toggle(key)}>
                                    <span class="w-2.5">{shut ? '▸' : '▾'}</span>{g.group}
                                </button>
                            {/if}
                            {#if !shut}
                                {#each g.rows as row (row.name)}
                                    {@render control(row)}
                                {/each}
                            {/if}
                        {/each}
                    {/if}
                    {#if split.more.length > 0}
                        {@const open = moreOpen[card.key] || filtering}
                        <button type="button" class={groupClass} aria-expanded={open} onclick={() => (moreOpen[card.key] = !moreOpen[card.key])}>
                            <span class="w-2.5">{open ? '▾' : '▸'}</span>more ({split.more.length})
                        </button>
                        {#if open}
                            {#each split.more as row (row.name)}
                                {@render control(row)}
                            {/each}
                        {/if}
                    {/if}
                </SidebarMenu>
            </SidebarGroupContent>
        {/if}
    </SidebarGroup>
    <Separator class="bg-slate-100" />
{/each}
