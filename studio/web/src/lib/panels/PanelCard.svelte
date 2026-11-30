<script lang="ts">
  // The panel card, beside the tree (design 8 of the page redesign). It is in the page only
  // when the selection is not empty; its close button clears the selection. Its title is the
  // name of what is selected and its kind word the kind of the row. Its content:
  // - a thing: PanelThing.svelte (its keys in groups, its facts, its checks), and at the foot
  //   the jobs of the thing with their state;
  // - a group: PanelTable.svelte (the table of the group);
  // - a gate: one row for each part, with the part as a link (CheckRows.svelte).
  // The card is read-only. The actions of a thing (Show text, Isolate, Fit) are in the ribbon.
  import Card from "#lib/blocks/Card.svelte";
  import type {
    Check,
    CraftMessage,
    JobMessage,
    SceneMessage,
    TreeNode,
  } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import CheckRows from "./CheckRows.svelte";
  import type { PanelState } from "./panel_state.svelte.ts";
  import PanelTable from "./PanelTable.svelte";
  import PanelThing from "./PanelThing.svelte";
  import { kindOf } from "./shell.ts";
  import { displayName, rowsOfGate } from "./thing.ts";
  import { firstNode } from "./tree.ts";

  type Props = {
    /** The name of the selected thing, group or gate. */
    title: string;
    /** The kind of the row of the selection (`strut`, `flap`, `group`, `gate`). */
    kind: string | null;
    /** The key of the selected thing in `craft.things`; null for a group or a gate. */
    name: string | null;
    /** The place inside the thing or the group, or null. */
    inside: string | null;
    group: string | null;
    gate: string | null;
    /** The count of the picks of the selection. */
    picks: number;
    craft: CraftMessage;
    tree: readonly TreeNode[];
    scene: SceneMessage | null;
    references: ReadonlyMap<string, ReferenceData>;
    layers: Layers;
    jobs: readonly JobMessage[];
    groupState: PanelState;
    /** Select the row `id` of the tree (a link of the card). */
    onrow: (id: string) => void;
    /** Open the text at the line of the selected thing. */
    ontext: () => void;
    /** The close button: clear the selection. */
    onclose: () => void;
    small?: boolean;
    width?: number;
  };
  let {
    title,
    kind,
    name,
    inside,
    group,
    gate,
    picks,
    craft,
    tree,
    scene,
    references,
    layers,
    jobs,
    groupState,
    onrow,
    ontext,
    onclose,
    small = $bindable(false),
    width = $bindable(340),
  }: Props = $props();

  const thing = $derived(name === null ? null : (craft.things[name] ?? null));
  /** The kind of the row of the thing itself (a flap gives its foil): the key of the small
   *  groups. */
  const ownKind = $derived(
    name === null ? "" : kindOf(tree, craft, name, null),
  );
  const thingJobs = $derived(
    name === null ? [] : jobs.filter((job) => job.things.includes(name)),
  );

  /** The act of the part link of a gate row: select the row of its part in the tree. Null
   *  for a row with no part or a part with no row: its words are not a link. */
  function pickOf(check: Check): (() => void) | null {
    const thing = check.thing;
    if (thing === null) return null;
    const id = firstNode(
      tree,
      (n) => n.thing === thing && n.inside === null,
    )?.id;
    return id === undefined ? null : () => onrow(id);
  }
</script>

{#snippet jobsFoot()}
  <ul class="panel-jobs" aria-label="jobs of this thing">
    {#each thingJobs as job (job.id)}
      <li class="panel-job" data-job={job.id}>
        <span class="panel-job-name" title={job.name}>{job.name}</span>
        <span class="panel-job-state">{job.state}</span>
      </li>
    {/each}
  </ul>
{/snippet}

<div class="panel-card" data-panel="selection">
  <Card
    {title}
    {kind}
    {onclose}
    foot={thingJobs.length > 0 ? jobsFoot : undefined}
    bind:small
    bind:width
    minWidth={240}
    maxWidth={600}
  >
    {#if name !== null && thing !== null}
      <PanelThing
        {name}
        {thing}
        kind={ownKind}
        {inside}
        {picks}
        {craft}
        {scene}
        {references}
        {layers}
        {groupState}
        {ontext}
      />
    {:else if gate !== null}
      <CheckRows
        rows={rowsOfGate(craft, gate)}
        label={(check) =>
          check.thing === null ? check.name : displayName(check.thing)}
        {pickOf}
      />
    {:else if group !== null}
      <PanelTable {group} {inside} {tree} {craft} {scene} {onrow} />
    {/if}
  </Card>
</div>

<style>
  /* the card is not higher than this box: its body scrolls */
  .panel-card {
    flex: 0 1 auto;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .panel-jobs {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .panel-job {
    display: flex;
    gap: 8px;
    min-height: 24px;
    align-items: center;
  }
  .panel-job-name {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .panel-job-state {
    flex: none;
    color: var(--panel-muted);
  }
</style>
