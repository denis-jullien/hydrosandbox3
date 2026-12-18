<script lang="ts">
  // The shell of the page (design 6 of the page redesign): it places the areas of the screen
  // and gives each of them what it shows. The header and the ribbon are solid bars at the top,
  // the foot line a solid bar at the bottom. Over the view, at fixed places: the tree card at
  // the left with the job status card below it; the panel card beside the tree, only when
  // something is selected; the bar of the view at the top centre of the strip right of them; the
  // parameters card at the top right, while the craft has a parameter or a params file (the bar
  // of the view is centred in the strip between the cards). The cards end above the foot line.
  // Between them is the view. Each area is a file of its own. This file holds the tree of the
  // page (the row of the selection, the crumb) and the widths of the cards. The tabs of the page
  // (state/tabs.svelte.ts) are in the header while the tab of a source file is open
  // (TabStrip.svelte); a double click on a row of SOURCES opens the tab of its file. The state of
  // the work of the active tab (the selection, the layers and the eyes, the open rows and the
  // filter of the tree) is `work` (state/work.svelte.ts); the parameters card is of the craft:
  // its state is in the work of the craft tab, in each tab. The code of the craft is in the
  // editor of the person (link/editor.ts): a `select` of the editor selects in the craft tab,
  // and a pick in the tree or in the view sends a `reveal` while the switch Editor is on. The
  // words of the selection, of the header and of the link are rules of shell.ts; which tools the
  // ribbon has is a rule of ribbon.ts, and the tools that are always there are in page_tools.ts.
  // This file gives each tool its action. The scene of the craft comes from the page (`scene`,
  // view/sets.ts): the ribbon and the panel card read it. The live desk (design 8 of the live
  // desk; `session.live`, live/state.svelte.ts): the rows of LIVE come after the tree of the
  // craft (tree.ts `withLive`), a LIVE row opens its live panel in the panel card, and its
  // states are in the band (shell.ts `liveBand`) and in the foot line (`plantWords`). At the
  // foot, right of the tree, is the dock of the live desk (design 8.3): the Flight card above the
  // time strip (live/TimeStrip.svelte, the commands of the plant). The Flight card shows while
  // the tree has its row (the server gives the row while a plant is known); its close button
  // hides it, and a click on its row shows it again. The panel card and the parameters card end
  // above the dock.
  import { untrack } from "svelte";
  import { revealOf, selectedOf } from "#lib/link/editor.ts";
  import type { Session } from "#lib/link/session.svelte.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import type { Tabs } from "#lib/state/tabs.svelte.ts";
  import { watchActs, type Work } from "#lib/state/work.svelte.ts";
  import type { PresetName } from "#lib/view/camera.ts";
  import { drawnPose } from "#lib/view/live_pose.ts";
  import type { CraftScene } from "#lib/view/sets.ts";
  import PlotCard from "#lib/live/plot/PlotCard.svelte";
  import TimeStrip from "#lib/live/TimeStrip.svelte";
  import FootLine from "./FootLine.svelte";
  import Header from "./Header.svelte";
  import JobCard from "./JobCard.svelte";
  import { notGood, type NotGood } from "./notgood.ts";
  import { pageActionsOf } from "./page_tools.ts";
  import PanelCard from "./PanelCard.svelte";
  import ParametersCard from "./ParametersCard.svelte";
  import { paramsShown, type Load } from "./params.ts";
  import { resultsOf, resultsRowOf } from "./results.ts";
  import { sourceStateOf } from "./source.ts";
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
    bandLine,
    chipShown,
    GAP,
    headerLines,
    linkWords,
    plantWords,
    subjectOf,
    VIEW_LEAST,
  } from "./shell.ts";
  import StateChip from "./StateChip.svelte";
  import TabStrip, { type Tab } from "./TabStrip.svelte";
  import TreeCard from "./TreeCard.svelte";
  import ViewBar from "./ViewBar.svelte";
  import {
    crumbLinks,
    findNode,
    nodeOfSelection,
    targetOf,
    withLive,
  } from "./tree.ts";

  /** The id of the row of the Flight card in the tree (design 8.1). */
  const FLIGHT_ROW = "live/plots/flight";

  type Props = {
    session: Session;
    /** The tabs of the page: each card shows the work of the active tab; the parameters card
     *  shows the work of the craft tab. */
    tabs: Tabs;
    /** The scene of the craft (view/sets.ts), or null. */
    scene: CraftScene | null;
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
    tabs,
    scene,
    ortho,
    cardsShown,
    grid,
    onfit,
    onpreset,
    oncamera,
    onfitthings,
    oncards,
    findOpen = $bindable(false),
    popoverOpen = $bindable(false),
  }: Props = $props();

  /** The least width of the panel card, CSS pixels. */
  const PANEL_LEAST = 240;
  /** The width of the parameters card, CSS pixels: a name of 24 characters, a number and the
   *  slider under them. */
  const PARAMS_WIDTH = 300;

  let treeWidth = $state(260);
  /** The width that the person chose for the panel card (its drag edge). */
  let panelWidth = $state(340);
  /** True while a pick of a thing in the tree or in the view shows its line in the editor (the
   *  switch Editor): on at the start, it lives while the page is open. */
  let follow = $state(true);
  let innerWidth = $state(1600);
  /** True while the layers card is open (the popover of the bar of the view). */
  let layersOpen = $state(false);
  /** True while the list of the state chip is open (a popover of the header). */
  let stateOpen = $state(false);
  /** True while the list of the sets of the parameters card is open (a popover). */
  let setsOpen = $state(false);
  /** Which groups of the panel card are small, by kind: it lives while the page is open. */
  const groupState = new PanelState();
  /** False after the close button of the Flight card; a click on its row shows it again. It
   *  lives while the page is open. */
  let flightOpen = $state(true);
  /** The height of the dock of the live desk, CSS pixels (0: nothing in it). */
  let dockHeight = $state(0);

  /** The work of the active tab. */
  const work = $derived(tabs.work);
  /** The work of the craft tab: the parameters card. */
  const craftWork = $derived(tabs.craft);
  const craft = $derived(session.craft);
  /** The tree of the picture shown with the rows of LIVE after it. Before the first good craft
   *  the rows of LIVE alone (design 8.1: a page always has LIVE), or null when there are none. */
  const tree = $derived(
    craft === null
      ? session.live.tree.length > 0
        ? session.live.tree
        : null
      : withLive(session.tree, session.live.tree),
  );
  const title = $derived(craft?.name ?? session.info?.file ?? "craft");
  /** The row of the selection in the tree. A selected kept result with no row now has the
   *  row of RESULTS that says why (results.ts). */
  const row = $derived.by(() => {
    if (tree === null) return null;
    const id = nodeOfSelection(tree, work.selection, work.clicked);
    if (id !== null) return findNode(tree, id);
    return resultsRowOf(tree, work.selection.group);
  });
  /** What is selected, in words (shell.ts): the one subject of the ribbon, the panel card,
   *  the crumb and the foot line. Null when nothing is selected. */
  const subject = $derived(subjectOf(craft, tree ?? [], work.selection, row));
  /** The key of the selected thing, or null (nothing, a group, a gate). */
  const name = $derived(subject?.thing ?? null);
  /** The path of the selection. A step that selects nothing (a section) has the id "": the
   *  header draws it as words, not as a link. */
  const crumb = $derived(
    tree === null || row === null ? [] : crumbLinks(tree, row.id),
  );

  // The lines of the header: the states of the link and of the craft, and a 3-D view that
  // did not start (the header stays after F9: the reason is always there).
  const lines = $derived(headerLines(session));
  const link = $derived(linkWords(session));
  /** The word of the plant beside the words of the link; none while the link is lost. */
  const plant = $derived(session.lost ? null : plantWords(session.live));
  /** What is not good, for the state chip (notgood.ts). */
  const notGoodRows = $derived(
    notGood(
      session.error,
      session.solve,
      craft === null ? [] : session.tree,
      craft?.picture ?? null,
    ),
  );

  // The tools of the selection and the action of each, by the id of the tool (ribbon.ts); the
  // tools that are always there and their actions (page_tools.ts).
  const drawn = $derived(drawnOf(scene, session.lattices, session.references));
  /** True while the view draws a live pose (a boolean: a new pose alone does not make the
   *  tools again). */
  const posed = $derived(drawnPose(session.live) !== null);
  const tools = $derived(
    toolsOf(work.selection, session, scene, work.layers, drawn, posed),
  );
  const actions = $derived(
    actionsOf({
      layers: work.layers,
      things: () => work.selection.things,
      fit: () => {
        const { selection, layers } = work;
        onfitthings(fitTargets(selection, session, scene, layers, drawn));
      },
    }),
  );

  function runTool(tool: ToolSpec) {
    const act = actions[tool.id];
    // ribbon.test.ts checks that each tool has an action: a tool with none is a fault
    if (act === undefined) throw new Error(`no action for the tool ${tool.id}`);
    act(tool);
  }

  const pageActions = pageActionsOf({
    follow: () => (follow = !follow),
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

  /** True while the parameters card shows. */
  const paramsOn = $derived(paramsShown(session.params));
  /** Whether a picture passed, for the words of a parameters card with no row. */
  const load = $derived<Load>(
    craft === null
      ? "none"
      : session.picture?.state === "failed"
        ? "failed"
        : "good",
  );
  /** The job that runs now: a change of a parameter waits for it. */
  const running = $derived(
    session.jobs.filter((job) => job.state === "running").at(-1)?.name ?? null,
  );
  /** The room of the parameters card at the right and the gap before it, CSS pixels. */
  const paramsRoom = $derived(paramsOn ? PARAMS_WIDTH + GAP : 0);
  /** The width of the panel card as it is drawn: in a narrow window it is narrower than the
   *  person chose (not below its least width), to keep some view right of it. */
  const panelDrawn = $derived(
    Math.min(
      panelWidth,
      Math.max(
        PANEL_LEAST,
        innerWidth - 3 * GAP - treeWidth - VIEW_LEAST - paramsRoom,
      ),
    ),
  );
  /** True while the tree has the row of the Flight card (design 8.1: the server gives it while
   *  a plant is known) and the person did not close the card. */
  const flightShown = $derived(
    flightOpen && findNode(session.live.tree, FLIGHT_ROW) !== null,
  );
  /** The room of the dock at the foot and the gap above it, CSS pixels. */
  const dockRoom = $derived(dockHeight > 0 ? dockHeight + GAP : 0);
  /** The right edge of the cards at the left and the gap after them, CSS pixels. */
  const freeLeft = $derived(
    2 * GAP + treeWidth + (subject === null ? 0 : panelDrawn + GAP),
  );

  // The rows of LIVE come apart from the tree of the craft (at each change of the link): a
  // row with rows below it opens in the tree of the tab the first time that it comes.
  $effect(() => {
    const nodes = session.live.tree;
    const open = work.treeOpen;
    untrack(() => open.takeLive(nodes));
  });

  // A new selection that did not come from the tree (the view): the nodes above its node open
  // in the tree, so that the tree shows it (the block Tree scrolls it into view). Only an act
  // of the person runs it: a new tree does not open again a row that the person closed.
  watchActs(
    () => work.selection,
    (selection) => {
      const from = selection.from;
      if (tree === null || from === null || from === "tree") return;
      const id = nodeOfSelection(tree, selection, null);
      if (id !== null) work.treeOpen.above(tree, id);
    },
  );

  // A `select` of the editor (the things of the line of its cursor) selects in the craft tab,
  // also while the tab of a file is active (that tab stays), and the tree of the craft tab opens
  // to its row. A key that the craft does not have is dropped; with no key left nothing
  // changes. Its source is `editor`: no `reveal` goes back.
  $effect(() => {
    const message = session.select;
    if (message === null) return;
    untrack(() => {
      const things = selectedOf(session.craft, message.things);
      if (things.length === 0) return;
      craftWork.selection.select(things, "editor");
      const id =
        tree === null ? null : nodeOfSelection(tree, craftWork.selection, null);
      if (tree !== null && id !== null) craftWork.treeOpen.above(tree, id);
    });
  });

  // Each pick of the person in the tree or in the view (the same thing again too) shows the line
  // of the thing in the editor (link/editor.ts `revealOf`) while the switch Editor is on. A change
  // of the tab is not a pick: it only notes the selection of the new tab.
  let seen: { selection: Selection; acts: number } | null = null;
  $effect(() => {
    const selection = work.selection;
    const acts = selection.acts;
    const before = seen;
    seen = { selection, acts };
    if (before?.selection !== selection || before.acts === acts) return;
    untrack(() => {
      if (!follow) return;
      const line = revealOf(craft, session.info, selection);
      if (line !== null) session.reveal(line.file, line.line, line.code);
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
    if (!cardsShown || !paramsOn) setsOpen = false;
  });
  // the page reads it at a click on the view: a click outside a popover only closes it
  $effect(() => void (popoverOpen = layersOpen || stateOpen || setsOpen));

  /** The selection of the active tab before the last click on a row of SOURCES, with the
   *  row: the first click of a double click selects the row, and the double click on that row
   *  gives the selection back before it opens the tab of the file (the tab keeps its own
   *  selection). */
  let beforeClick: {
    id: string;
    work: Work;
    selection: Pick<
      Work["selection"],
      "things" | "inside" | "group" | "gate" | "from"
    >;
    clicked: string | null;
  } | null = null;

  /** A click on the row `id` of the tree: select what the row holds (a gate, a thing with
   *  the place inside it, a group with the place inside it). A section and a row with no key
   *  (Mesh) select nothing. */
  function pickRow(id: string) {
    const node = tree === null ? null : findNode(tree, id);
    // with no craft the tree has the rows of LIVE only: a click on one selects it
    if (node === null) return;
    const { things, inside, group, gate, from } = work.selection;
    beforeClick = id.startsWith("files/")
      ? {
          id,
          work,
          selection: { things, inside, group, gate, from },
          clicked: work.clicked,
        }
      : null;
    work.clicked = id;
    if (id === FLIGHT_ROW) flightOpen = true;
    const target = targetOf(node);
    if (target !== null) work.selection.selectTarget(target, "tree");
  }

  /** A click on a step of the crumb or on a link of the panel card: as a click on its row;
   *  the tree shows the row. */
  function pickCrumb(id: string) {
    pickRow(id);
    if (tree !== null) work.treeOpen.above(tree, id);
  }

  /** A double click on the row `id`, or its key O (`byKey`): a row of SOURCES opens the tab
   *  of its file. The tab where a double click was made gets back its selection of before its
   *  first click; a key does not change the selection of that tab. */
  function openRow(id: string, byKey: boolean) {
    if (!id.startsWith("files/")) return;
    const before = beforeClick;
    beforeClick = null;
    if (!byKey && before !== null && before.id === id) {
      const { selection: was, work: clickedIn } = before;
      const from = was.from ?? "tree";
      if (was.gate !== null) clickedIn.selection.selectGate(was.gate, from);
      else if (was.group !== null)
        clickedIn.selection.selectGroup(was.group, from, was.inside);
      else clickedIn.selection.select(was.things, from, was.inside); // none: a clear
      clickedIn.clicked = before.clicked;
    }
    tabs.open(id.slice("files/".length));
  }

  /** The tabs of the strip: the craft, then each open file with the sign of its kind. */
  const tabList = $derived<Tab[]>([
    {
      id: null,
      label: title,
      title: `The craft ${title}`,
      icon: null,
      closable: false,
    },
    ...tabs.sources.map(({ file }) => ({
      id: file,
      label: file.split("/").at(-1) ?? file,
      title: `The file ${file}`,
      icon: craft?.files.find((each) => each.shown === file)?.kind ?? null,
      closable: true,
    })),
  ]);

  /** A click on a row of the list of the state chip: a check selects the row of its thing,
   *  else of its gate (notgood.ts). */
  function pickNotGood(item: NotGood) {
    if (item.row !== null) pickCrumb(item.row);
  }
</script>

<svelte:window bind:innerWidth />

{#snippet strip()}
  <TabStrip
    tabs={tabList}
    active={tabs.active}
    ongo={(id) => tabs.go(id)}
    onclose={(id) => tabs.close(id)}
  />
{/snippet}

<div
  class="shell"
  style:--free-left={`${freeLeft}px`}
  style:--tree-width={`${treeWidth}px`}
  style:--panel-left={`${2 * GAP + treeWidth}px`}
  style:--params-width={`${PARAMS_WIDTH}px`}
  style:--params-room={`${paramsRoom}px`}
  style:--dock-room={`${dockRoom}px`}
>
  <div class="header-place">
    <Header
      {title}
      {crumb}
      oncrumb={pickCrumb}
      {lines}
      strip={tabs.sources.length > 0 ? strip : undefined}
    >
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
        kind={kindWord(work.selection, subject, row)}
        {tools}
        onrun={runTool}
        {follow}
        onfollow={() => (follow = !follow)}
      />
    </div>

    <div class="left-column">
      <TreeCard
        craft={title}
        {tree}
        waiting={craft === null}
        fault={session.error !== null && craft === null
          ? bandLine(session.error, session.info, {
              craft: null,
              craftOfThisLink: false,
            })
          : null}
        selected={row?.id ?? null}
        open={work.treeOpen.open}
        ontoggle={(id, isOpen) => work.treeOpen.set(id, isOpen)}
        bind:filter={work.filter}
        onrow={pickRow}
        picture={session.picture}
        eyeOf={(id) => work.layers.eyeOf(id)}
        oneye={(id, on) => work.layers.eye(id, on)}
        onopen={openRow}
        bind:width={treeWidth}
      />
      <JobCard jobs={session.jobs} onstop={(job) => session.stop(job)} />
    </div>

    {#if tree !== null && subject !== null}
      <div class="panel-place">
        <PanelCard
          title={subject.title}
          kind={subject.kind}
          {name}
          group={work.selection.group}
          gate={work.selection.gate}
          {craft}
          solve={session.solve}
          results={resultsOf(session, session.results)}
          {tree}
          {scene}
          references={session.references}
          sourceOf={(file) =>
            sourceStateOf(session, session.sources, session.jobs, file)}
          layers={work.layers}
          jobs={session.jobs}
          live={session.live}
          liveLost={session.lost}
          {groupState}
          onrow={pickCrumb}
          onclose={() => work.selection.clear()}
          bind:width={() => panelDrawn, (w) => (panelWidth = w)}
        />
      </div>
    {/if}

    <div class="view-tools-place">
      <ViewBar
        {ortho}
        {onfit}
        {onpreset}
        {oncamera}
        layers={work.layers}
        references={session.references}
        bind:layersOpen
      />
    </div>

    {#if paramsOn && session.params !== null}
      <div class="params-place">
        <ParametersCard
          params={session.params}
          changes={session.changes}
          onuse={(set) => session.useSet(set)}
          {load}
          {running}
          error={session.error}
          bind:small={craftWork.paramsSmall}
          bind:setsOpen
        />
      </div>
    {/if}

    <!-- the dock of the live desk: the Flight card above the time strip -->
    <div class="dock-place" bind:clientHeight={dockHeight}>
      {#if flightShown}
        <div class="dock-card">
          <PlotCard
            live={session.live}
            visible={cardsShown}
            onclose={() => (flightOpen = false)}
          />
        </div>
      {/if}
      <TimeStrip
        live={session.live}
        command={session.command}
        lost={session.lost}
      />
    </div>

    <div class="foot-place">
      <FootLine
        name={subject?.title ?? null}
        kind={subject?.kind ?? null}
        {grid}
        {link}
        {plant}
        plantFault={session.live.state === "faulted" ||
          session.live.state === "stale"}
        backend={session.backend}
        error={session.error}
      />
    </div>
  </div>
</div>

<style>
  .shell {
    /* the top of the cards: under the two solid bars; their bottom: above the foot line */
    --cards-top: calc(var(--header-height) + var(--ribbon-height) + var(--gap));
    --cards-bottom: calc(var(--foot-height) + var(--gap));
    --cards-height: calc(100vh - var(--cards-top) - var(--cards-bottom));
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
    bottom: calc(var(--cards-bottom) + var(--dock-room));
    left: var(--panel-left);
    display: flex;
    flex-direction: column;
    pointer-events: none;
  }
  /* the bar of the view: at the top centre of the strip between the cards at the left and the
     parameters card */
  .view-tools-place {
    position: fixed;
    top: var(--cards-top);
    left: var(--free-left);
    right: calc(var(--gap) + var(--params-room));
    pointer-events: none;
  }
  /* the parameters card: at the top right */
  .params-place {
    position: fixed;
    top: var(--cards-top);
    bottom: calc(var(--cards-bottom) + var(--dock-room));
    right: var(--gap);
    display: flex;
    flex-direction: column;
    pointer-events: none;
  }
  /* the dock of the live desk: at the foot, right of the tree; the time strip and the plot card
     above it have the width of the dock, so the slots of the strip stay in place */
  .dock-place {
    position: fixed;
    left: var(--panel-left);
    right: var(--gap);
    bottom: var(--cards-bottom);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: var(--gap);
    pointer-events: none;
  }
  .dock-card {
    display: flex;
    flex-direction: column;
    align-self: stretch;
    min-width: 0;
  }
</style>
