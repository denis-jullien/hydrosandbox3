<script lang="ts">
  // One group of rows of the panel card (design 8 of the page redesign): a title row with a
  // chevron, then its rows. A click on the title makes the group small (its title only) or
  // full again; the card keeps that state by the kind of the thing (panel_state.svelte.ts).
  // A new value of `reveal` scrolls the group into the view of the card (the group of the
  // flap of a flap row); the title of that group has the ground of the selection.
  import { tick, type Snippet } from "svelte";
  import Icon from "#lib/blocks/Icon.svelte";

  type Props = {
    /** The id of the group (`data-group`): `keys`, `from`, `flaps.port_half`, `drives`,
     *  `mass-on`, `totals`, `items`, `checks`. */
    id: string;
    title: string;
    /** A count beside the title (the rows of the group), or null. */
    count?: number | null;
    small?: boolean;
    /** True: the group is the place inside the selection (its title has the ground of the
     *  selection). */
    chosen?: boolean;
    /** A new number scrolls the group into view; null: no scroll. */
    reveal?: number | null;
    children: Snippet;
  };
  let {
    id,
    title,
    count = null,
    small = $bindable(false),
    chosen = false,
    reveal = null,
    children,
  }: Props = $props();

  let box: HTMLElement;
  const bodyId = $props.id();

  $effect(() => {
    if (reveal === null) return;
    void tick().then(() => box?.scrollIntoView({ block: "nearest" }));
  });
</script>

<section
  class="panel-group"
  class:small
  class:group-chosen={chosen}
  data-group={id}
  data-chosen={chosen ? "" : undefined}
  aria-current={chosen ? "true" : undefined}
  bind:this={box}
>
  <h3 class="group-title">
    <button
      type="button"
      class="group-toggle"
      aria-expanded={!small}
      aria-controls={bodyId}
      onclick={() => (small = !small)}
    >
      <span class="group-chevron"><Icon name="chevron" /></span>
      <span class="group-name" {title}>{title}</span>
      {#if count !== null}<span class="group-count">{count}</span>{/if}
    </button>
  </h3>
  <div class="group-body" id={bodyId} hidden={small}>
    {@render children()}
  </div>
</section>

<style>
  /* a rule above each group but the first of the card */
  .panel-group {
    border-top: 1px solid var(--panel-border);
  }
  .panel-group:first-child {
    border-top: none;
  }
  .group-title {
    margin: 0;
    font-size: var(--font-size);
    font-weight: 600;
  }
  .group-toggle {
    display: flex;
    align-items: center;
    gap: 4px;
    width: 100%;
    height: 32px;
    padding: 0 4px 0 0;
    border-radius: var(--control-radius);
    font-weight: 600;
    text-align: start;
    cursor: pointer;
  }
  .group-toggle:hover {
    background: var(--hover-background);
  }
  /* the group of the selection: the chosen ground and a bar at its left (a shape, not a
     colour only), as the selected row of the tree */
  .group-chosen .group-toggle {
    background: var(--chosen-background);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  .group-toggle:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .group-chevron {
    display: inline-flex;
    flex: none;
    color: var(--panel-muted);
    transition: transform 120ms ease-out;
  }
  .small .group-chevron {
    transform: rotate(-90deg);
  }
  .group-name {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .group-count {
    flex: none;
    color: var(--panel-muted);
    font-weight: 400;
  }
  .group-body {
    padding: 0 0 8px;
  }
  .group-body[hidden] {
    display: none;
  }
  @media (prefers-reduced-motion: reduce) {
    .group-chevron {
      transition: none;
    }
  }
</style>
