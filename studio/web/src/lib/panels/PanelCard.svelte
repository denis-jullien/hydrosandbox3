<script lang="ts">
  // The panel card, beside the tree (design 8 of the page redesign). It is in the page only
  // when the selection is not empty; its close button clears the selection. Its title is the
  // name of what is selected and its kind word the kind of the row. Its content:
  // - a thing: PanelThing.svelte (its keys in groups, what a servo drives, its facts, its
  //   checks), and at the foot the jobs of the thing with their state. A place inside a thing
  //   (a flap) has the title of its row and a first line `flap of <foil>` with the foil as a
  //   link;
  // - the group Mass: PanelMass.svelte (the ledger and the totals of the craft);
  // - another group: PanelTable.svelte (the table of the group);
  // - a gate: one row for each part, with the part as a link (CheckRows.svelte).
  // The card is read-only. The actions of a thing (Show text, Isolate, Fit) are in the ribbon.
  //
  // A piece tab (`piece` is not null; design 6.2 of the piece tabs) gives the card its piece in
  // the form of the craft (`craft`, `tree`), so the same parts show it. What differs is what
  // the design names: a thing has the group `In the craft` and the line of a worse copy;
  // `Placement` has its card (PanelPlacement.svelte); Mass has the point masses of the piece
  // and a link to the totals of the craft; a value of the top file is a link to the craft tab.
  // The totals of a point mass are not in a piece tab (design 6.2: the totals are in the craft
  // tab). The scene is the scene of the tab (view/tab_scene.ts): in a piece tab, what a servo
  // drives, the mass on the frame of a part and the ledger read the scene of the piece.
  import Card from "#lib/blocks/Card.svelte";
  import {
    GROUP,
    type Check,
    type CraftMessage,
    type JobMessage,
    type TreeNode,
  } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import type { TabScene } from "#lib/view/tab_scene.ts";
  import CheckRows from "./CheckRows.svelte";
  import { ledgerOf, massRows, thingTotals } from "./mass.ts";
  import PanelPlacement from "./PanelPlacement.svelte";
  import { copiesOf, finalOf, worseOf, type PieceView } from "./tabs.ts";
  import PanelMass from "./PanelMass.svelte";
  import type { PanelState } from "./panel_state.svelte.ts";
  import PanelTable from "./PanelTable.svelte";
  import PanelThing from "./PanelThing.svelte";
  import { kindOf, kindText } from "./shell.ts";
  import {
    displayName,
    drivesOf,
    massOf,
    ownerOf,
    rowsOfGate,
  } from "./thing.ts";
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
    /** The scene of the active tab (view/tab_scene.ts). */
    scene: TabScene | null;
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
    /** A piece tab: its piece, its scene and its links to the craft tab; null in the craft
     *  tab. */
    piece?: PieceView | null;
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
    piece = null,
    small = $bindable(false),
    width = $bindable(340),
  }: Props = $props();

  const thing = $derived(name === null ? null : (craft.things[name] ?? null));
  /** The kind of the row of the thing itself (a flap gives its foil): the key of the small
   *  groups. */
  const ownKind = $derived(
    name === null ? "" : kindOf(tree, craft, name, null),
  );
  /** The thing of a place inside it (a flap of its foil), as a link, or null. */
  const owner = $derived(name === null ? null : ownerOf(tree, name, inside));
  /** What a servo drives, as links (empty for another thing). */
  const drives = $derived(name === null ? [] : drivesOf(tree, scene, name));
  /** The point masses on the frame of a part, as links (empty for another thing). */
  const masses = $derived(name === null ? [] : massOf(tree, scene, name));
  /** The ledger of the group Mass, of the scene of the tab (a piece has no totals). */
  const ledger = $derived(ledgerOf(scene, massRows(tree)));
  /** The totals of the craft for the body and a point mass (an item of the ledger); not in a
   *  piece tab. */
  const totals = $derived(
    name === null || piece !== null ? null : thingTotals(ledger, name),
  );
  /** The row of the thing itself in the tree. */
  const ownRow = $derived(
    name === null
      ? null
      : firstNode(tree, (n) => n.thing === name && n.inside === null),
  );
  /** In a piece tab: the copies of the thing in the craft, and a worse copy. */
  const inCraft = $derived(
    piece === null || name === null ? null : copiesOf(piece.piece, name),
  );
  const worse = $derived(
    piece === null || ownRow === null
      ? null
      : worseOf(piece.piece, piece.craft, ownRow),
  );
  /** The name of a thing on the screen: the label of its row (the written name in a piece
   *  tab), else its key with no prefix. */
  const labelOf = (thing: string) =>
    firstNode(tree, (n) => n.thing === thing && n.inside === null)?.label ??
    displayName(thing);
  /** The thing of the craft that the jobs of this thing name: the thing itself, or in a piece
   *  tab its copy as written (a job names the things of the craft). */
  const jobThing = $derived(
    name === null || piece === null ? name : finalOf(piece.piece, name),
  );
  const thingJobs = $derived(
    jobThing === null
      ? []
      : jobs.filter((job) => job.things.includes(jobThing)),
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
      {#if owner !== null}
        <p class="owner-line">
          {kindText(owner.kind)} of
          <button
            type="button"
            class="owner-link"
            title={`Select ${owner.name}`}
            onclick={() => onrow(owner.id)}
          >
            {owner.name}
          </button>
        </p>
      {/if}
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
        {drives}
        {masses}
        {totals}
        {onrow}
        {ontext}
        {inCraft}
        {worse}
        oncopy={(thing) => piece?.oncopy(thing)}
      />
    {:else if gate !== null}
      <CheckRows
        rows={rowsOfGate(craft, gate)}
        label={(check) =>
          check.thing === null ? check.name : labelOf(check.thing)}
        {pickOf}
      />
    {:else if group === GROUP.mass}
      <PanelMass
        {ledger}
        {groupState}
        {onrow}
        ontotals={piece === null ? null : piece.ontotals}
      />
    {:else if group === GROUP.placement && piece !== null}
      <PanelPlacement
        piece={piece.piece}
        {groupState}
        ontop={(file, line) => piece.ontop(file, line, null)}
        oncopy={(thing) => piece.oncopy(thing)}
      />
    {:else if group !== null}
      <PanelTable
        {group}
        {inside}
        {tree}
        {craft}
        {scene}
        {onrow}
        away={piece === null
          ? null
          : { files: piece.piece.files, ontop: piece.ontop }}
      />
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
  .owner-line {
    margin: 0 0 6px;
    color: var(--panel-muted);
  }
  .owner-link {
    color: var(--accent);
    cursor: pointer;
  }
  .owner-link:hover {
    text-decoration: underline;
  }
  .owner-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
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
