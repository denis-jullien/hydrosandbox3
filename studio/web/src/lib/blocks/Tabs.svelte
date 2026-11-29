<script lang="ts">
  // A strip of tabs on SvTabs of @svgrid/grid (WAI-ARIA tabs: arrow keys, roving focus). Many
  // tabs scroll (SvTabs shows its scroll buttons); no tab is cut. SvTabs has no title for a
  // tab: this block puts the `title` of each tab on its button after each change.
  import { SvTabs } from "@svgrid/grid";

  type Tab = { id: string; label: string; title: string };
  type Props = {
    tabs: readonly Tab[];
    value: string | null;
    ariaLabel: string;
    onchange: (id: string) => void;
  };
  let { tabs, value, ariaLabel, onchange }: Props = $props();

  let strip: HTMLDivElement;

  $effect(() => {
    const titles = new Map(tabs.map((t) => [t.id, t.title]));
    void value;
    for (const button of strip.querySelectorAll<HTMLElement>("[data-tab]")) {
      const title = titles.get(button.dataset.tab ?? "");
      if (title !== undefined) button.title = title;
    }
  });
</script>

<div class="tabs" bind:this={strip}>
  <SvTabs
    tabs={tabs.map(({ id, label }) => ({ id, label }))}
    value={value ?? undefined}
    onChange={onchange}
    {ariaLabel}
  />
</div>

<style>
  .tabs :global(.sv-tabs__tab) {
    font-size: var(--font-size-small);
    padding: 6px 10px;
    color: var(--panel-muted);
  }
  .tabs :global(.sv-tabs__tab.is-active) {
    color: var(--accent);
  }
</style>
