<script lang="ts">
  // The shell of the page (design 6 of the page redesign): it places the areas of the screen
  // and gives each of them what it shows. The header and the ribbon are solid bars at the top,
  // the foot line a solid bar at the bottom. Over the view, at fixed places: the tree card at
  // the left with the job status card below it; the panel card beside the tree, only when
  // something is selected; the bar of the view at the top centre of the strip right of them;
  // the text card at the right, below the row of that bar and above the axes marker, only
  // while it is open. Between them is the view. Each area is a file of its own. This file
  // holds the one tree of the page (its open rows: tree_open.svelte.ts; the row of the
  // selection, the crumb) and the widths of the cards. The words of the selection, of the
  // header and of the link are rules of shell.ts; which tools the ribbon has is a rule of
  // ribbon.ts, and the tools that are always there are in page_tools.ts. This file gives each
  // tool its action.
  import { untrack } from "svelte";
  import type { Session } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import type { TextFocus } from "#lib/state/text.svelte.ts";
  import { faultOfNode, firstFault } from "#lib/text/faults.ts";
  import { MARKER_HEIGHT } from "#lib/view/axes.ts";
  import type { PresetName } from "#lib/view/camera.ts";
  import { errorsKey, FaultOpen } from "./fault_open.ts";
  import FootLine from "./FootLine.svelte";
  import Header from "./Header.svelte";
  import JobCard from "./JobCard.svelte";
  import { notGood, type NotGood } from "./notgood.ts";
  import { pageActionsOf } from "./page_tools.ts";
  import PanelCard from "./PanelCard.svelte";
  import { PanelState } from "./panel_state.svelte.ts";
  import QuickFind from "./QuickFind.svelte";
  import Ribbon from "./Ribbon.svelte";
  import {
    actionsOf,
    drawnOf,
    fitTargets,
    kindWord,
    toolsOf,
    type ToolSpec,
  } from "./ribbon.ts";
  import {
    chipShown,
    GAP,
    headerLines,
    linkWords,
    placeWords,
    subjectOf,
    VIEW_LEAST,
  } from "./shell.ts";
  import StateChip from "./StateChip.svelte";
  import TextCard from "./TextCard.svelte";
  import TreeCard from "./TreeCard.svelte";
  import ViewBar from "./ViewBar.svelte";
  import {
    crumbLinks,
    findNode,
    nodeOfSelection,
    targetOf,
    withReferenceGroups,
  } from "./tree.ts";
  import { TreeOpen } from "./tree_open.svelte.ts";

  type Props = {
    session: Session;
    selection: Selection;
    layers: Layers;
    focus: TextFocus;
    ortho: boolean;
    /** False after F9: only the header shows. The cards keep their state. */
    cardsShown: boolean;
    /** The step of the grid for the foot line (`grid 0.1 m`), or null: the grid is off. */
    grid: string | null;
    onfit: () => void;
    onpreset: (name: PresetName) => void;
    oncamera: (ortho: boolean) => void;
    /** Fit the view to the things `things`. */
    onfitthings: (things: readonly string[]) => void;
    /** Open the text card at the line of the selected thing, or close it. */
    ontext: () => void;
    /** Hide the cards or show them again (the key F9). */
    oncards: () => void;
    /** True while the list of Quick find is open (the page owns it: its key opens it). */
    findOpen?: boolean;
    /** True while a popover of the shell is open (the layers card, the list of the state
     *  chip): the page reads it so that a click on the view only closes it. */
    popoverOpen?: boolean;
  };
  let {
    session,
    selection,
    layers,
    focus,
    ortho,
    cardsShown,
    grid,
    onfit,
    onpreset,
    oncamera,
    onfitthings,
    ontext,
    oncards,
    findOpen = $bindable(false),
    popoverOpen = $bindable(false),
  }: Props = $props();

  /** The least width of the panel card, CSS pixels. */
  const PANEL_LEAST = 240;

  let treeWidth = $state(260);
  /** The widths that the person chose (the drag edges). The text card is not in the page
   *  while it is closed: its width is kept here. */
  let panelWidth = $state(340);
  let textWidth = $state(420);
  let innerWidth = $state(1600);
  /** True while the layers card is open (the popover of the bar of the view). */
  let layersOpen = $state(false);
  /** True while the list of the state chip is open (a popover of the header). */
  let stateOpen = $state(false);
  /** Which groups of the panel card are small, by kind: it lives while the page is open. */
  const groupState = new PanelState();
  /** The row of the last click: a thing can have more than one row (a foil and its flaps). */
  let clicked = $state<string | null>(null);
  /** The open rows of the tree (tree_open.svelte.ts). */
  const rows = new TreeOpen();

  const craft = $derived(session.craft);
  const tree = $derived(
    craft === null ? null : withReferenceGroups(craft.tree, session.references),
  );
  const title = $derived(craft?.vessel?.name ?? session.top ?? "craft");
  /** The row of the selection in the tree. */
  const row = $derived.by(() => {
    if (tree === null) return null;
    const id = nodeOfSelection(tree, selection, clicked);
    return id === null ? null : findNode(tree, id);
  });
  /** What is selected, in words (shell.ts): the one subject of the ribbon, the panel card,
   *  the crumb and the foot line. Null when nothing is selected. */
  const subject = $derived(subjectOf(craft, selection, row));
  /** The key of the selected thing, or null (nothing, a group, a gate). */
  const name = $derived(subject?.thing ?? null);
  const place = $derived(placeWords(craft, name));
  /** The path of the selection. A step that selects nothing (a section, a piece) has the
   *  id "": the header draws it as words, not as a link. */
  const crumb = $derived(
    tree === null || row === null ? [] : crumbLinks(tree, row.id),
  );

  // The lines of the header: the states of the link and of the craft, and a 3-D view that
  // did not start (the header stays after F9: the reason is always there).
  const lines = $derived(headerLines(session));
  const link = $derived(linkWords(session));
  /** What is not good, for the state chip (notgood.ts). */
  const notGoodRows = $derived(notGood(craft));

  // The tools of the selection and the action of each, by the id of the tool (ribbon.ts); the
  // tools that are always there and their actions (page_tools.ts).
  const drawn = $derived(drawnOf(session.parts, session.references));
  const tools = $derived(
    toolsOf(selection, craft, session.scene, layers, drawn),
  );
  const actions = $derived(
    actionsOf({
      layers,
      things: () => selection.things,
      showText: () => focus.goToSelected(),
      fit: () =>
        onfitthings(fitTargets(selection, craft, session.scene, layers, drawn)),
    }),
  );

  function runTool(tool: ToolSpec) {
    const act = actions[tool.id];
    // ribbon.test.ts checks that each tool has an action: a tool with none is a fault
    if (act === undefined) throw new Error(`no action for the tool ${tool.id}`);
    act(tool);
  }

  const pageActions = pageActionsOf({
    text: () => ontext(),
    fitAll: () => onfit(),
    preset: (preset) => onpreset(preset),
    camera: (ortho) => oncamera(ortho),
    layers: () => (layersOpen = true),
    hideCards: () => oncards(),
  });

  /** A tool chosen in Quick find: the tool of the ribbon of now with that id, else the tool
   *  that is always there with that id. An id of no tool is a fault, as in `runTool`. */
  function runToolById(id: string) {
    const tool = tools.find((t) => t.id === id);
    if (tool !== undefined) return runTool(tool);
    const act = pageActions[id];
    if (act === undefined) throw new Error(`no action for the tool ${id}`);
    act();
  }

  /** The width of the panel card as it is drawn: in a narrow window it is narrower than the
   *  person chose (not below its least width), to keep some view right of it. */
  const panelDrawn = $derived(
    Math.min(
      panelWidth,
      Math.max(PANEL_LEAST, innerWidth - 3 * GAP - treeWidth - VIEW_LEAST),
    ),
  );
  /** The right edge of the cards at the left and the gap after them, CSS pixels. */
  const freeLeft = $derived(
    2 * GAP + treeWidth + (subject === null ? 0 : panelDrawn + GAP),
  );
  /** The height of the bar of the view (two rows in a narrow strip), CSS pixels: the text
   *  card starts below it. */
  let barHeight = $state(32);

  // The open rows at each new tree (tree_open.svelte.ts).
  $effect(() => {
    const now = craft?.tree;
    if (!now) return;
    const builds = craft.vessel !== null;
    untrack(() => rows.take(now, builds));
  });

  // New errors of the text open the text card at the first error with no click, one time for
  // the same errors (fault_open.ts): a person who closed the card does not get it again when
  // the same errors come in the next generation. Each craft message goes to the rule, also
  // one with no error, so that errors after a fix open the card again.
  const faultOpen = new FaultOpen();
  $effect(() => {
    const now = craft;
    const key = errorsKey(now);
    untrack(() => {
      if (now === null) return;
      const act = faultOpen.take(key);
      // the errors changed: the old fault goes (a craft with no error leaves none)
      if (act === "clear") focus.clearFault();
      if (act !== "open") return;
      const fault = firstFault(now, session.files);
      if (fault !== null) focus.showFault(fault);
    });
  });

  // A new selection that did not come from the tree (the view, the text): the nodes above its
  // node open, so that the tree shows it (the block Tree scrolls it into view). Only an act of
  // the person runs it: a new tree does not open again a row that the person closed.
  $effect(() => {
    void selection.acts;
    untrack(() => {
      const from = selection.from;
      if (tree === null || from === null || from === "tree") return;
      const id = nodeOfSelection(tree, selection, null);
      if (id !== null) rows.above(tree, id);
    });
  });

  // F9 hides the cards: an open layers card and an open list of the state chip close. Each is
  // a popover at the end of the document, outside the box that F9 hides, and it stays closed
  // when the cards come back. (The chip stays in the header, but its list covers the view as
  // a card does.) A chip that goes (the link is lost) closes its list too: else the list
  // stays open with no chip, and a click on the view does nothing (`popoverOpen`).
  $effect(() => {
    if (!cardsShown) layersOpen = false;
    if (!cardsShown || !chipShown(session)) stateOpen = false;
  });
  // the page reads it at a click on the view: a click outside a popover only closes it
  $effect(() => void (popoverOpen = layersOpen || stateOpen));

  /** A click on the row `id` of the tree: select what the row holds (a gate, a thing with
   *  the place inside it, a group with the place inside it). A section and a piece select
   *  nothing. A group or a reference with a fault of the text or of its read also shows that
   *  fault in the text (faults.ts, `faultOfNode`). */
  function pickRow(id: string) {
    const node = tree === null ? null : findNode(tree, id);
    if (craft === null || tree === null || node === null) return;
    clicked = id;
    const target = targetOf(node);
    if (target !== null) selection.selectTarget(target, "tree");
    const fault = faultOfNode(
      node,
      tree,
      craft,
      session.references,
      session.files,
    );
    if (fault !== null) focus.showFault(fault);
  }

  /** A click on a step of the crumb or on a link of the panel card: as a click on its row;
   *  the tree shows the row. */
  function pickCrumb(id: string) {
    pickRow(id);
    if (tree !== null) rows.above(tree, id);
  }

  /** A click on a row of the list of the state chip: an error opens the text at its line; a
   *  check selects the row of its thing, else of its gate (notgood.ts). */
  function pickNotGood(item: NotGood) {
    if (item.error !== null) {
      const fault = firstFault({ errors: [item.error] }, session.files);
      if (fault !== null) focus.showFault(fault);
    } else if (item.row !== null) pickCrumb(item.row);
  }
</script>

<svelte:window bind:innerWidth />

<div
  class="shell"
  style:--free-left={`${freeLeft}px`}
  style:--tree-width={`${treeWidth}px`}
  style:--panel-left={`${2 * GAP + treeWidth}px`}
  style:--view-bar-height={`${barHeight}px`}
  style:--marker-height={`${MARKER_HEIGHT}px`}
>
  <div class="header-place">
    <Header {title} {crumb} oncrumb={pickCrumb} {lines}>
      {#snippet chip()}
        <!-- no chip before the first craft, nor while the link is lost or waits for its
             craft: the line of the header says the state (an old "all good" is not shown) -->
        {#if chipShown(session)}
          <StateChip
            rows={notGoodRows}
            onrow={pickNotGood}
            bind:open={stateOpen}
          />
        {/if}
      {/snippet}
      {#snippet find()}
        <QuickFind
          bind:open={findOpen}
          {tree}
          {tools}
          onrow={pickCrumb}
          ontool={runToolById}
        />
      {/snippet}
    </Header>
  </div>

  <!-- F9 hides all but the header; the cards keep their state (widths, small, open rows,
       filter) -->
  <div hidden={!cardsShown}>
    <div class="ribbon-place">
      <Ribbon
        kind={kindWord(selection, subject, row)}
        {tools}
        onrun={runTool}
        textOpen={focus.open}
        {ontext}
      />
    </div>

    <div class="left-column">
      <TreeCard
        craft={title}
        {tree}
        selected={row?.id ?? null}
        open={rows.open}
        ontoggle={(id, isOpen) => rows.set(id, isOpen)}
        onrow={pickRow}
        bind:width={treeWidth}
      />
      <JobCard jobs={session.jobs} onstop={(job) => session.stop(job)} />
    </div>

    {#if craft !== null && tree !== null && subject !== null}
      <div class="panel-place">
        <PanelCard
          title={subject.title}
          kind={subject.kind}
          {name}
          inside={subject.inside}
          group={selection.group}
          gate={selection.gate}
          picks={selection.picks}
          {craft}
          {tree}
          scene={session.scene}
          references={session.references}
          {layers}
          jobs={session.jobs}
          {groupState}
          onrow={pickCrumb}
          ontext={() => focus.goToSelected()}
          onclose={() => selection.clear()}
          bind:width={() => panelDrawn, (w) => (panelWidth = w)}
        />
      </div>
    {/if}

    <div class="view-tools-place" bind:offsetHeight={barHeight}>
      <ViewBar
        {ortho}
        {onfit}
        {onpreset}
        {oncamera}
        {layers}
        references={session.references}
        bind:layersOpen
      />
    </div>

    {#if focus.open}
      <div class="text-place">
        <TextCard
          {session}
          {selection}
          {focus}
          {freeLeft}
          bind:width={textWidth}
        />
      </div>
    {/if}

    <div class="foot-place">
      <FootLine
        name={subject?.title ?? null}
        kind={subject?.kind ?? null}
        {place}
        {grid}
        {link}
        backend={session.backend}
        errors={craft?.errors.length ?? 0}
      />
    </div>
  </div>
</div>

<style>
  .shell {
    /* the top of the cards: under the two solid bars; their bottom: above the foot line */
    --cards-top: calc(var(--header-height) + var(--ribbon-height) + var(--gap));
    --cards-bottom: calc(var(--foot-height) + var(--gap));
  }
  .header-place,
  .ribbon-place,
  .foot-place {
    position: fixed;
    left: 0;
    right: 0;
  }
  .header-place {
    top: 0;
  }
  .ribbon-place {
    top: var(--header-height);
  }
  .foot-place {
    bottom: 0;
  }
  /* the tree, and the job status card at its foot; between and beside the cards is the view */
  .left-column {
    position: fixed;
    top: var(--cards-top);
    bottom: var(--cards-bottom);
    left: var(--gap);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: var(--gap);
    pointer-events: none;
  }
  .panel-place {
    position: fixed;
    top: var(--cards-top);
    bottom: var(--cards-bottom);
    left: var(--panel-left);
    display: flex;
    flex-direction: column;
    pointer-events: none;
  }
  /* the bar of the view: at the top centre of the strip right of the cards at the left */
  .view-tools-place {
    position: fixed;
    top: var(--cards-top);
    left: var(--free-left);
    right: var(--gap);
    pointer-events: none;
  }
  /* the text card: under the row of the bar of the view (the bar can reach over the right
     side), above the axes marker */
  .text-place {
    position: fixed;
    top: calc(var(--cards-top) + var(--view-bar-height) + var(--gap));
    bottom: calc(var(--cards-bottom) + var(--marker-height) + var(--gap));
    right: var(--gap);
    display: flex;
    flex-direction: column;
    pointer-events: none;
  }
</style>
