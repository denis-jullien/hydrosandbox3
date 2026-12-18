<script lang="ts">
  // The panel card, beside the tree (design 8 of the page redesign). It is in the page only
  // when the selection is not empty; its close button clears the selection. Its title is the
  // name of what is selected and its kind word the kind of the row. Its content:
  // - a thing: PanelThing.svelte (its values, its facts, its checks), and at the foot the jobs
  //   of the thing with their state; a source file (`files.<shown>`) also SourcePanel.svelte
  //   (its elements, its curves and its sections, or the groups of a reference file);
  // - the group Mass: PanelMass.svelte (the ledger and the totals of the craft);
  // - the group Mesh: the state line of the row Mesh of the tree (its mark and its note: the
  //   server makes the words), then each check that is not good with its part as a link and
  //   then its name (CheckRows.svelte), then each warning of the solve with its thing as a
  //   link. The gate rows of the tree give the full table of the checks by gate;
  // - a row of RESULTS (the group of the key of its line): the state line of the row (its mark
  //   and its note, from the server; with no such row now, the row that says why), then the
  //   rows of its line (results.ts) when the `results` message is of the craft shown: the
  //   lines of an earlier picture are not shown;
  // - another group: PanelTable.svelte (the table of the group; Checks gives its gates);
  // - a gate: one row for each part, with the part as a link (CheckRows.svelte);
  // - a row of LIVE (a key that starts with `live.`, design 8.1 of the live desk; tree.ts
  //   `livePanelOf`): `live.plant` the Plant panel (live/PlantPanel.svelte),
  //   `live.diagnostics.<name>` the panel of that status (live/DiagnosticPanel.svelte). A plot
  //   row (`live.plots.<name>`) has no content here: its plot is a card of its own.
  // The checks and the warnings of a solve of an earlier picture than the craft are old.
  // The card is read-only. The actions of a thing (Isolate, Fit) are in the ribbon.
  import Card from "#lib/blocks/Card.svelte";
  import {
    GROUP,
    type Check,
    type CraftMessage,
    type JobMessage,
    type ResultsMessage,
    type SolveMessage,
    type TreeNode,
  } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import DiagnosticPanel from "#lib/live/DiagnosticPanel.svelte";
  import PlantPanel from "#lib/live/PlantPanel.svelte";
  import type { LiveState } from "#lib/live/state.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import type { CraftScene } from "#lib/view/sets.ts";
  import CheckRows from "./CheckRows.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import PanelGroup from "./PanelGroup.svelte";
  import { ledgerOf, massRows, thingTotals } from "./mass.ts";
  import PanelMass from "./PanelMass.svelte";
  import type { PanelState } from "./panel_state.svelte.ts";
  import PanelTable from "./PanelTable.svelte";
  import PanelThing from "./PanelThing.svelte";
  import { isResultsGroup, panelRows, resultsRowOf } from "./results.ts";
  import SourcePanel from "./SourcePanel.svelte";
  import ValueRows from "./ValueRows.svelte";
  import type { SourceState } from "./source.ts";
  import { kindOf } from "./shell.ts";
  import { displayName, massOf, meshChecks, rowsOfGate } from "./thing.ts";
  import { firstNode, livePanelOf } from "./tree.ts";

  type Props = {
    /** The name of the selected thing, group or gate. */
    title: string;
    /** The kind of the row of the selection (`strut`, `flap`, `group`, `gate`). */
    kind: string | null;
    /** The key of the selected thing in `craft.things` or of a row of LIVE; null for a group
     *  or a gate. */
    name: string | null;
    group: string | null;
    gate: string | null;
    /** The craft shown; null before the first good craft (then only a row of LIVE has a
     *  subject). */
    craft: CraftMessage | null;
    /** The checks of the solve, or null before they come. */
    solve: SolveMessage | null;
    /** The kept results of the craft shown (results.ts, `resultsOf`), or null. */
    results: ResultsMessage | null;
    tree: readonly TreeNode[];
    /** The scene of the craft (view/sets.ts). */
    scene: CraftScene | null;
    references: ReadonlyMap<string, ReferenceData>;
    /** The state of the `source` of a file, by its shown path (source.ts, `sourceStateOf`). */
    sourceOf: (file: string) => SourceState;
    layers: Layers;
    jobs: readonly JobMessage[];
    /** The live desk: the content of a row of LIVE. */
    live: LiveState;
    /** True while the link to the server is lost (the Plant panel says it). */
    liveLost?: boolean;
    groupState: PanelState;
    /** Select the row `id` of the tree (a link of the card). */
    onrow: (id: string) => void;
    /** The close button: clear the selection. */
    onclose: () => void;
    small?: boolean;
    width?: number;
  };
  let {
    title,
    kind,
    name,
    group,
    gate,
    craft,
    solve,
    results,
    tree,
    scene,
    references,
    sourceOf,
    layers,
    jobs,
    live,
    liveLost = false,
    groupState,
    onrow,
    onclose,
    small = $bindable(false),
    width = $bindable(340),
  }: Props = $props();

  const thing = $derived(
    name === null || craft === null ? null : (craft.things[name] ?? null),
  );
  /** The live panel of a row of LIVE, or null. */
  const livePanel = $derived(livePanelOf(name));
  /** The kind of the row of the thing itself (a flap gives its foil): the key of the small
   *  groups. */
  const ownKind = $derived(
    name === null || craft === null ? "" : kindOf(tree, craft, name, null),
  );
  /** The point masses on the frame of a part, as links (empty for another thing). */
  const masses = $derived(name === null ? [] : massOf(tree, scene, name));
  /** The ledger of the group Mass, of the scene. */
  const ledger = $derived(ledgerOf(scene, massRows(tree)));
  /** The totals of the craft for the body and a point mass (an item of the ledger). */
  const totals = $derived(name === null ? null : thingTotals(ledger, name));
  /** The name of a thing on the screen: the label of its row, else the label of the thing,
   *  else its key with no prefix. */
  const labelOf = (thing: string) =>
    firstNode(tree, (n) => n.thing === thing && n.inside === null)?.label ??
    craft?.things[thing]?.label ??
    displayName(thing);
  /** The picture of the craft shown: a solve of an earlier picture is old. */
  const picture = $derived(craft?.picture ?? 0);
  /** The row Mesh of the tree: its mark and its note are the state of the mesh. */
  const meshRow = $derived(firstNode(tree, (n) => n.group === GROUP.mesh));
  /** The small state of the group `id` of the card of the group Mesh. */
  const isSmall = (id: string) => groupState.isSmall("mesh", id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall("mesh", id, small);
  /** The act of a link to the row of the thing `thing`, or null (no row). */
  function rowLink(thing: string): (() => void) | null {
    const id = firstNode(
      tree,
      (n) => n.thing === thing && n.inside === null,
    )?.id;
    return id === undefined ? null : () => onrow(id);
  }
  /** The jobs of this thing. */
  const thingJobs = $derived(
    name === null ? [] : jobs.filter((job) => job.things.includes(name)),
  );

  /** The act of the part link of a gate row: select the row of its part in the tree. Null
   *  for a row with no part or a part with no row: its words are not a link. */
  function pickOf(check: Check): (() => void) | null {
    return check.thing === null ? null : rowLink(check.thing);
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
        {solve}
        {picture}
        {references}
        {layers}
        {groupState}
        {masses}
        {totals}
        {onrow}
      />
      {#if name.startsWith("files.")}
        <SourcePanel
          state={sourceOf(name.slice("files.".length))}
          {references}
          kind={ownKind}
          {groupState}
        />
      {/if}
    {:else if livePanel?.panel === "plant"}
      <PlantPanel {live} {tree} {groupState} lost={liveLost} />
    {:else if livePanel?.panel === "diagnostic"}
      <DiagnosticPanel name={livePanel.name} {live} {tree} {groupState} />
    {:else if gate !== null}
      <CheckRows
        rows={rowsOfGate(solve, gate, picture)}
        label={(check) =>
          check.thing === null ? check.name : labelOf(check.thing)}
        {pickOf}
      />
    {:else if group === GROUP.mass}
      <PanelMass {ledger} {groupState} {onrow} />
    {:else if group === GROUP.mesh}
      {@const checks = meshChecks(solve, picture).filter(
        (check) => check.state !== "good" && check.state !== "old",
      )}
      {@const old = solve !== null && solve.picture < picture}
      {@const warnings = (solve?.warnings ?? []).map((each) => ({
        ...each,
        text: old ? `old: ${each.text}` : each.text,
      }))}
      <p class="mesh-state" data-mesh-state={meshRow?.state ?? "waiting"}>
        <Mark mark={meshRow?.mark ?? null} word={meshRow?.state ?? null} />
        <span>{meshRow?.note ?? ""}</span>
      </p>
      {#if checks.length > 0}
        <PanelGroup
          id="checks"
          title="Checks that are not good"
          count={checks.length}
          bind:small={() => isSmall("checks"), (on) => setSmall("checks", on)}
        >
          <CheckRows
            rows={checks}
            label={(check) =>
              check.thing === null ? check.name : labelOf(check.thing)}
            after={(check) => (check.thing === null ? "" : check.name)}
            {pickOf}
          />
        </PanelGroup>
      {/if}
      {#if warnings.length > 0}
        <PanelGroup
          id="warnings"
          title="Warnings"
          count={warnings.length}
          bind:small={
            () => isSmall("warnings"), (on) => setSmall("warnings", on)
          }
        >
          <ul class="mesh-warnings">
            {#each warnings as warning, k (k)}
              {@const link = rowLink(warning.thing)}
              <li class="mesh-warning" data-warning={warning.thing}>
                <span class="warning-sign" aria-hidden="true">⚠</span>
                {#if link !== null}
                  <button type="button" class="warning-link" onclick={link}>
                    {labelOf(warning.thing)}
                  </button>
                {:else}
                  <span>{labelOf(warning.thing)}</span>
                {/if}
                <span class="warning-text">{warning.text}</span>
              </li>
            {/each}
          </ul>
        </PanelGroup>
      {/if}
    {:else if group !== null && isResultsGroup(group)}
      {@const resultRow = resultsRowOf(tree, group)}
      {@const rows = panelRows(results, group)}
      <p class="mesh-state" data-results-state={resultRow?.state ?? "waiting"}>
        <!-- the note beside it says the state: a screen reader reads it one time -->
        <span class="results-mark" aria-hidden="true">
          <Mark mark={resultRow?.mark ?? null} word={resultRow?.note ?? null} />
        </span>
        <span>{resultRow?.note ?? ""}</span>
      </p>
      {#if rows.length > 0}<ValueRows {rows} />{/if}
    {:else if group !== null}
      <PanelTable {group} {tree} {scene} {onrow} />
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
  .mesh-state {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 4px 0 8px;
  }
  .results-mark {
    display: inline-flex;
  }
  .mesh-warnings {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .mesh-warning {
    display: grid;
    grid-template-columns: 14px minmax(0, 1fr);
    column-gap: 8px;
    padding: 2px;
  }
  .warning-sign {
    color: var(--mark-busy);
    text-align: center;
  }
  .warning-link {
    justify-self: start;
    color: var(--accent);
    cursor: pointer;
  }
  .warning-link:hover {
    text-decoration: underline;
  }
  .warning-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
  .warning-text {
    grid-column: 2;
    color: var(--panel-muted);
    overflow-wrap: anywhere;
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
