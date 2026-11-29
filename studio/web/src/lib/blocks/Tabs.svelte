<script lang="ts">
  // A strip of tabs on the tabs of the kit (WAI-ARIA tabs: arrow keys, one tab in the tab
  // order). The chosen tab has the accent text and a bar at its foot. Many tabs scroll in the
  // strip; no tab is cut, and the chosen tab comes into view. Each tab has a hover text.
  import * as Tabs from "#lib/kit/tabs/index.ts";

  type Tab = { id: string; label: string; title: string };
  type Props = {
    tabs: readonly Tab[];
    value: string | null;
    ariaLabel: string;
    onchange: (id: string) => void;
  };
  let { tabs, value, ariaLabel, onchange }: Props = $props();

  let strip: HTMLDivElement;

  // The chosen tab comes into view. Only the strip moves, not the page around it.
  $effect(() => {
    void value;
    const tab = strip.querySelector<HTMLElement>(
      '[role="tab"][aria-selected="true"]',
    );
    if (tab === null) return;
    const at = tab.getBoundingClientRect();
    const view = strip.getBoundingClientRect();
    if (at.left < view.left) strip.scrollLeft -= view.left - at.left;
    else if (at.right > view.right) strip.scrollLeft += at.right - view.right;
  });
</script>

<div class="tabs" bind:this={strip}>
  <Tabs.Root
    bind:value={
      () => value ?? "",
      (next) => {
        if (next !== value) onchange(next);
      }
    }
  >
    <Tabs.List variant="line" aria-label={ariaLabel} class="p-0">
      {#each tabs as tab (tab.id)}
        <Tabs.Trigger
          value={tab.id}
          title={tab.title}
          class="flex-none px-2 data-active:text-primary data-active:hover:text-primary group-data-[variant=line]/tabs-list:after:bottom-0 after:bg-primary"
        >
          {tab.label}
        </Tabs.Trigger>
      {/each}
    </Tabs.List>
  </Tabs.Root>
</div>

<style>
  .tabs {
    overflow-x: auto;
    scrollbar-width: thin;
    border-bottom: 1px solid var(--panel-border);
  }
</style>
