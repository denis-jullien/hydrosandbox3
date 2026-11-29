<script lang="ts">
  // The floating panels over the view (design 9.1), at fixed places: the tree at the left, the
  // panel of the selected thing beside it, the layers at the foot of the left side, the bar of
  // the view at the top centre, the jobs at the foot. The right side stays free for the text
  // panel (Task 10). Between the panels is the view.
  import { untrack } from "svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import type { Session } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import type { PresetName } from "#lib/view/camera.ts";
  import JobStrip from "./JobStrip.svelte";
  import LayersPanel from "./LayersPanel.svelte";
  import ThingPanel from "./ThingPanel.svelte";
  import TreePanel from "./TreePanel.svelte";
  import ViewBar from "./ViewBar.svelte";
  import { openNodes, withReferenceGroups } from "./tree.ts";

  type Props = {
    session: Session;
    selection: Selection;
    layers: Layers;
    ortho: boolean;
    onfit: () => void;
    onpreset: (name: PresetName) => void;
    oncamera: (ortho: boolean) => void;
    /** Fit the view to the selected things. */
    onfitthings: () => void;
    /** The right edge of the panels at the left and the gap after them, CSS pixels. */
    freeLeft?: number;
  };
  let {
    session,
    selection,
    layers,
    ortho,
    onfit,
    onpreset,
    oncamera,
    onfitthings,
    freeLeft = $bindable(0),
  }: Props = $props();

  const GAP = 8;
  /** The height of the title of a panel and of the space under its body, CSS pixels. */
  const TITLE = 56;

  let treeWidth = $state(320);
  let thingWidth = $state(340);
  let layersHeight = $state(0);
  let innerHeight = $state(800);
  let open = $state.raw<ReadonlySet<string>>(new Set());
  let lastTree: TreeNode[] | null = null;
  let seen = false;
  /** True when a craft of this page built: Parts opened then. */
  let built = false;

  const craft = $derived(session.craft);
  const tree = $derived(
    craft === null ? null : withReferenceGroups(craft.tree, session.references),
  );
  const title = $derived(craft?.vessel?.name ?? session.top ?? "craft");
  const name = $derived(
    selection.things.find((key) => craft?.things[key] !== undefined) ?? null,
  );
  const part = $derived(
    selection.things.length === 1 &&
      session.scene?.parts.some((p) => p.name === selection.things[0])
      ? selection.things[0]
      : null,
  );
  $effect(() => {
    freeLeft = 2 * GAP + treeWidth + (name === null ? 0 : thingWidth + GAP);
  });
  const upper = $derived(
    `${Math.max(120, innerHeight - 3 * GAP - layersHeight - TITLE)}px`,
  );

  // The open nodes: at the first tree, each step with an error; after that they stay by id,
  // and a step with a new error opens. Parts opens at the first craft that builds.
  $effect(() => {
    const now = craft?.tree;
    if (!now) return;
    const builds = craft.vessel !== null;
    untrack(() => {
      open = openNodes(seen ? open : null, lastTree, now, builds, built);
      seen = true;
      built ||= builds;
      lastTree = now;
    });
  });

  function toggle(id: string, isOpen: boolean) {
    const next = new Set(open);
    if (isOpen) next.add(id);
    else next.delete(id);
    open = next;
  }
</script>

<svelte:window bind:innerHeight />

<div class="top">
  <ViewBar {ortho} {onfit} {onpreset} {oncamera} />
</div>

<div class="left">
  <TreePanel
    {title}
    {tree}
    things={selection.things}
    {open}
    ontoggle={toggle}
    onpick={(thing) => selection.select([thing], "tree")}
    bind:width={treeWidth}
    maxHeight={upper}
  />
  <div class="foot" bind:offsetHeight={layersHeight}>
    <LayersPanel
      {layers}
      references={session.references}
      {part}
      maxHeight={`${Math.round(innerHeight * 0.4)}px`}
    />
  </div>
</div>

{#if craft !== null && name !== null}
  <div class="beside" style:left={`${2 * GAP + treeWidth}px`}>
    <ThingPanel
      {name}
      thing={craft.things[name]}
      places={craft.places}
      scene={session.scene}
      references={session.references}
      isolated={layers.isolated?.includes(name) ?? false}
      canFit={name.startsWith("frames.") ||
        name.startsWith("references.") ||
        session.scene?.parts.some((p) => p.name === name) === true}
      onisolate={() => layers.isolate(selection.things)}
      onshowall={() => layers.showAll()}
      onfit={onfitthings}
      bind:width={thingWidth}
      maxHeight={upper}
    />
  </div>
{/if}

<JobStrip jobs={session.jobs} onstop={(job) => session.stop(job)} />

<style>
  .left {
    position: fixed;
    top: var(--gap);
    left: var(--gap);
    bottom: var(--gap);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    align-items: flex-start;
    gap: var(--gap);
    pointer-events: none; /* between the panels is the view */
  }
  /* the bar of the view: at the top centre of the strip right of the panels at the left */
  .top {
    position: fixed;
    top: var(--gap);
    left: var(--free-left, 0px);
    right: var(--gap);
    display: flex;
    justify-content: safe center;
    pointer-events: none;
  }
  .foot {
    pointer-events: none;
  }
  .beside {
    position: fixed;
    top: var(--gap);
    pointer-events: none;
  }
</style>
