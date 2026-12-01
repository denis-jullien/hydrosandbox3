<script lang="ts">
  // The shell of the page (design 6 of the page redesign): it places the areas of the screen
  // and gives each of them what it shows. The header and the ribbon are solid bars at the top,
  // the foot line a solid bar at the bottom. Over the view, at fixed places: the tree card at
  // the left with the job status card below it; the panel card beside the tree, only when
  // something is selected; the bar of the view at the top centre of the strip right of them;
  // the text card at the right, below the row of that bar, only while it is open. Between them
  // is the view. Each area is a file of its own. This file holds the tree of the page (the row
  // of the selection, the crumb) and the widths of the cards. The state of the work (the
  // selection, the layers, the open rows and the filter of the tree, the text card) is that of
  // the active tab (state/tabs.svelte.ts): each reader takes `tab` at the time of use. The
  // words of the selection, of the header and of the link are rules of shell.ts; which tools
  // the ribbon has is a rule of ribbon.ts, and the tools that are always there are in
  // page_tools.ts. This file gives each tool its action.
  //
  // The tabs (design 6 of the piece tabs): the tab strip is in the header (TabStrip.svelte). A
  // piece tab gives the cards its piece in the form of the craft (tabs.ts `pieceCraft`: its
  // tree, its things, its checks), so the same cards show the craft and a piece. The links to
  // the craft tab (a copy of a thing, a line of the top file, the totals of the craft) go to the
  // craft tab and act there.
  import { tick, untrack } from "svelte";
  import { GROUP, type TreeNode } from "#lib/link/protocol.ts";
  import type { Session } from "#lib/link/session.svelte.ts";
  import {
    CRAFT_TAB,
    watchActs,
    type TabState,
    type Tabs,
  } from "#lib/state/tabs.svelte.ts";
  import { faultOfNode, firstFault, type Fault } from "#lib/text/faults.ts";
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
  import TabStrip from "./TabStrip.svelte";
  import {
    absentWords,
    asWrittenWords,
    faultTabOf,
    filesOfPiece,
    finalOf,
    goneWords,
    pieceCraft,
    pieceNamed,
    pieceOf,
    pieceRowOf,
    writtenOf,
    type PieceView,
  } from "./tabs.ts";
  import TextCard from "./TextCard.svelte";
  import TreeCard from "./TreeCard.svelte";
  import ViewBar from "./ViewBar.svelte";
  import {
    crumbLinks,
    findNode,
    firstNode,
    nodeOfSelection,
    targetOf,
    withReferenceGroups,
  } from "./tree.ts";

  type Props = {
    session: Session;
    /** The tabs of the page: each card shows the active one. */
    tabs: Tabs;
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
     *  chip, the list of the `+` of the tabs): the page reads it so that a click on the view
     *  only closes it. */
    popoverOpen?: boolean;
  };
  let {
    session,
    tabs,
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
  /** True while the list of the `+` of the tab strip is open (a popover of the header). */
  let piecesOpen = $state(false);
  /** Which groups of the panel card are small, by kind: it lives while the page is open. */
  const groupState = new PanelState();
  /** The active tab. */
  const tab = $derived(tabs.active);

  const craft = $derived(session.craft);
  /** The tree of the craft tab: the tree of the craft with the groups of the references. */
  const craftTree = $derived(
    craft === null ? null : withReferenceGroups(craft.tree, session.references),
  );
  const title = $derived(craft?.vessel?.name ?? session.top ?? "craft");
  /** The piece of the active tab; null in the craft tab, and in a piece tab whose piece the
   *  text has not now (a text with an error: the tab stays, its tree is empty). */
  const piece = $derived(pieceNamed(craft, tab.use));
  const absent = $derived(tab.use !== null && craft !== null && piece === null);
  /** The craft in the form of the active tab: the craft, or its piece (tabs.ts). */
  const shown = $derived(
    craft === null || tab.use === null
      ? craft
      : piece === null
        ? null
        : pieceCraft(craft, piece),
  );
  /** The tree of the active tab. */
  const tree = $derived(tab.use === null ? craftTree : (shown?.tree ?? null));
  /** The files of the active tab: each file of the session, or the files of the piece (the
   *  piece file first; none while the text has not its piece). The paths as one text: a new
   *  craft with the same files of the piece gives no new list. */
  const piecePaths = $derived(
    tab.use === null ? null : (piece?.files.join("\n") ?? ""),
  );
  const files = $derived(
    piecePaths === null
      ? session.files
      : piecePaths === ""
        ? []
        : filesOfPiece(session.files, { files: piecePaths.split("\n") }),
  );
  /** The row of the selection in the tree. */
  const row = $derived.by(() => {
    if (tree === null) return null;
    const id = nodeOfSelection(tree, tab.selection, tab.clicked);
    return id === null ? null : findNode(tree, id);
  });
  /** A piece row of the craft tab that is the row of the selection: the last click in the tree
   *  was on it, the selection is empty and had no act after it (a piece row selects nothing). */
  const pieceRow = $derived.by(() => {
    if (tab.use !== null || tree === null || tab.clicked === null) return null;
    if (!tab.selection.empty || tab.clickedActs !== tab.selection.acts)
      return null;
    const node = findNode(tree, tab.clicked);
    return node?.icon === "piece" ? node : null;
  });
  /** What is selected, in words (shell.ts): the one subject of the ribbon, the panel card,
   *  the crumb and the foot line. Null when nothing is selected. */
  const subject = $derived(subjectOf(shown, tab.selection, row));
  /** The key of the selected thing, or null (nothing, a group, a gate). */
  const name = $derived(subject?.thing ?? null);
  const place = $derived(placeWords(shown, name));
  /** The path of the selection. A step that selects nothing (a section, a piece) has the
   *  id "": the header draws it as words, not as a link. */
  const crumb = $derived(
    tree === null || row === null ? [] : crumbLinks(tree, row.id),
  );

  // The lines of the header: the states of the link and of the craft, and a 3-D view that
  // did not start (the header stays after F9: the reason is always there).
  const lines = $derived(headerLines(session));
  const link = $derived(linkWords(session));
  /** What is not good, for the state chip (notgood.ts): of the craft, in each tab. */
  const notGoodRows = $derived(notGood(craft));

  /** The tabs of the strip: the craft has its name and no close button. */
  const stripTabs = $derived(
    tabs.list.map((each) => ({
      id: each.id,
      label: each.use ?? title,
      closable: each.use !== null,
    })),
  );
  /** The `use` names of the pieces of the craft, in the order of `use`. */
  const pieceNames = $derived(craft?.pieces.map((each) => each.use) ?? []);

  // The tools of the selection and the action of each, by the id of the tool (ribbon.ts); the
  // tools that are always there and their actions (page_tools.ts).
  const drawn = $derived(drawnOf(session.parts, session.references));
  /** The piece that the selection of the craft tab can open in a tab (`Open in tab`). */
  const openable = $derived(
    tab.use === null ? pieceOf(craft, tab.selection, pieceRow) : null,
  );
  const tools = $derived(
    toolsOf(tab.selection, shown, session.scene, tab.layers, drawn, {
      inPiece: tab.use !== null,
      open: openable,
    }),
  );
  const actions = $derived(
    actionsOf({
      layers: tab.layers,
      things: () => tab.selection.things,
      showText: () => tab.text.goToSelected(),
      fit: () => {
        const { selection, layers } = tab;
        onfitthings(fitTargets(selection, shown, session.scene, layers, drawn));
      },
      openInTab: () => {
        if (openable !== null) openPiece(openable);
      },
      showInCraft: () => {
        const first = tab.selection.things[0];
        const final =
          piece === null || first === undefined ? null : finalOf(piece, first);
        if (final !== null) showInCraft(final);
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

  // New errors of the text open the text card at the first error with no click, one time for
  // the same errors (fault_open.ts): a person who closed the card does not get it again when
  // the same errors come in the next generation. Each craft message goes to the rule, also
  // one with no error, so that errors after a fix open the card again. The fault goes to the
  // tab of its file (`faultTo`) with no change of tab; a craft with no error clears the fault
  // of each tab.
  const faultOpen = new FaultOpen();
  $effect(() => {
    const now = craft;
    const key = errorsKey(now);
    untrack(() => {
      if (now === null) return;
      const act = faultOpen.take(key);
      // the errors changed: the old fault goes (a craft with no error leaves none)
      if (act === "clear") for (const each of tabs.list) each.text.clearFault();
      if (act !== "open") return;
      const fault = firstFault(now, session.files);
      if (fault !== null) faultTo(fault, false);
    });
  });

  /** Show `fault` in the text card of the tab of its file (tabs.ts `faultTabOf`): the active
   *  piece tab when the file is a file of its piece, else the craft tab (the text card of a
   *  piece tab has the files of the piece only). `go`: an act of the person, the page goes to
   *  the craft tab; else the craft tab gets the fault and the active tab stays. */
  function faultTo(fault: Fault, go: boolean) {
    if (tab.use === null || faultTabOf(fault.file, piece) !== null)
      return tab.text.showFault(fault);
    if (go) inCraft((target) => target.text.showFault(fault));
    else tabs.list[0].text.showFault(fault);
  }

  // A new selection that did not come from the tree (the view, the text): the nodes above its
  // node open in the tree of the active tab, so that the tree shows it (the block Tree scrolls
  // it into view). Only an act of the person runs it: a new tree does not open again a row that
  // the person closed, and a change of tab is not an act. An act of the person also ends the
  // words of the tabs that closed in the foot line.
  watchActs(
    () => tabs.active.selection,
    (selection) => {
      tabs.forgetGone();
      const from = selection.from;
      if (tree === null || from === null || from === "tree") return;
      const id = nodeOfSelection(tree, selection, null);
      if (id !== null) tab.treeOpen.above(tree, id);
    },
  );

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
  $effect(() => void (popoverOpen = layersOpen || stateOpen || piecesOpen));

  /** Select in the tab `target` what the row `id` of its tree `nodes` holds, as a click on it
   *  (the click is kept: a thing can have more rows), and open the rows above it. */
  function selectRow(target: TabState, nodes: TreeNode[], id: string) {
    const node = findNode(nodes, id);
    if (node === null) return;
    target.clicked = id;
    const picked = targetOf(node);
    if (picked !== null) target.selection.selectTarget(picked, "tree");
    target.clickedActs = target.selection.acts;
    target.treeOpen.above(nodes, id);
  }

  /** A click on the row `id` of the tree: select what the row holds (a gate, a thing with
   *  the place inside it, a group with the place inside it). A section and a piece select
   *  nothing. A group or a reference with a fault of the text or of its read also shows that
   *  fault in the text (faults.ts, `faultOfNode`). */
  function pickRow(id: string) {
    const node = tree === null ? null : findNode(tree, id);
    if (shown === null || tree === null || node === null) return;
    const { selection } = tab;
    tab.clicked = id;
    const target = targetOf(node);
    if (target !== null) selection.selectTarget(target, "tree");
    tab.clickedActs = selection.acts;
    const fault = faultOfNode(
      node,
      tree,
      shown,
      session.references,
      session.files,
    );
    if (fault !== null) faultTo(fault, true);
  }

  /** A click on a step of the crumb or on a link of the panel card: as a click on its row;
   *  the tree shows the row. */
  function pickCrumb(id: string) {
    pickRow(id);
    if (tree !== null) tab.treeOpen.above(tree, id);
  }

  /** A click on a row of the list of the state chip: an error opens the text at its line; a
   *  check selects the row of its thing, else of its gate (notgood.ts), in the craft tab. */
  function pickNotGood(item: NotGood) {
    const id = item.row;
    if (item.error !== null) {
      const fault = firstFault({ errors: [item.error] }, session.files);
      if (fault !== null) faultTo(fault, true);
    } else if (id !== null) {
      if (tab.use === null) pickCrumb(id);
      else
        inCraft((target) => {
          if (craftTree !== null) selectRow(target, craftTree, id);
        });
    }
  }

  /** Go to the craft tab, then act on it when its cards are in the page: a text card made
   *  again for the tab then sees the ask of `act`. */
  function inCraft(act: (target: TabState) => void) {
    const target = tabs.list[0];
    tabs.go(CRAFT_TAB);
    void tick().then(() => act(target));
  }

  /** Go to the craft tab and select the thing `thing` of the craft there (its row). */
  function showInCraft(thing: string) {
    inCraft((target) => {
      const nodes = craftTree;
      const id =
        nodes === null
          ? undefined
          : firstNode(nodes, (n) => n.thing === thing && n.inside === null)?.id;
      if (nodes !== null && id !== undefined) selectRow(target, nodes, id);
      else target.selection.select([thing], "tree");
    });
  }

  /** Go to the craft tab and open its text card at `file`:`line` (a key of the top file). The
   *  row of the value `value` is selected when the craft tree has one; with no value, the piece
   *  row of `use` (a piece row selects nothing: the selection is cleared). */
  function toTop(
    file: string,
    line: number,
    value: string | null,
    use: string,
  ) {
    inCraft((target) => {
      const nodes = craftTree;
      if (craft !== null && nodes !== null) {
        const node =
          value === null
            ? pieceRowOf(craft, nodes, use)
            : firstNode(
                nodes,
                (n) => n.group === GROUP.values && n.inside === value,
              );
        if (node !== null && targetOf(node) === null) target.selection.clear();
        if (node !== null) selectRow(target, nodes, node.id);
      }
      target.text.goToLine(file, line);
    });
  }

  /** Open the tab of the piece `use`, or go to it. A new tab takes the thing that the craft
   *  tab has selected when it is of that piece, under its written name (`writtenOf`); a tab
   *  that is open keeps its own selection. */
  function openPiece(use: string) {
    const found = pieceNamed(craft, use);
    if (found === null) return;
    const opened = tabs.list.some((each) => each.use === use);
    const from = tabs.active;
    const first = from.use === null ? from.selection.things[0] : undefined;
    const written = first === undefined ? null : writtenOf(found, first);
    const next = tabs.open(use);
    tabs.forgetGone();
    if (opened || written === null) return;
    next.selection.select([written], "tree");
    const id = nodeOfSelection(found.tree, next.selection, null);
    if (id !== null) next.treeOpen.above(found.tree, id);
  }

  /** A double click on the row `id` of the tree: a piece row of the craft tab opens its tab. */
  function openRow(id: string) {
    if (tab.use !== null || tree === null) return;
    const use = pieceOf(craft, { things: [] }, findNode(tree, id));
    if (use !== null) openPiece(use);
  }

  /** Go to the tab `id` (the tab strip). */
  function goTab(id: string) {
    tabs.go(id);
    tabs.forgetGone();
  }

  /** Close the tab `id` (its close button, or Delete on it). */
  function closeTab(id: string) {
    tabs.close(id);
    tabs.forgetGone();
  }

  /** What the cards of a piece tab need beyond its piece in the form of the craft. */
  const pieceView = $derived.by((): PieceView | null => {
    if (craft === null || piece === null) return null;
    const use = piece.use;
    return {
      piece,
      craft,
      scene: session.scene?.pieces[use] ?? null,
      oncopy: showInCraft,
      ontop: (file, line, value) => toTop(file, line, value, use),
      ontotals: () =>
        inCraft((target) => {
          const mass =
            craftTree === null
              ? null
              : firstNode(
                  craftTree,
                  (n) => n.group === GROUP.mass && n.inside === null,
                );
          if (craftTree !== null && mass !== null)
            selectRow(target, craftTree, mass.id);
        }),
    };
  });
</script>

<svelte:window bind:innerWidth />

<div
  class="shell"
  style:--free-left={`${freeLeft}px`}
  style:--tree-width={`${treeWidth}px`}
  style:--panel-left={`${2 * GAP + treeWidth}px`}
  style:--view-bar-height={`${barHeight}px`}
>
  <div class="header-place">
    <Header {crumb} oncrumb={pickCrumb} {lines}>
      {#snippet strip()}
        <TabStrip
          tabs={stripTabs}
          active={tab.id}
          pieces={pieceNames}
          ongo={goTab}
          onclose={closeTab}
          onopen={openPiece}
          bind:listOpen={piecesOpen}
        />
      {/snippet}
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
          pieces={pieceNames}
          onopen={openPiece}
        />
      {/snippet}
    </Header>
  </div>

  <!-- F9 hides all but the header; the cards keep their state (widths, small, open rows,
       filter) -->
  <div hidden={!cardsShown}>
    <div class="ribbon-place">
      <Ribbon
        kind={kindWord(tab.selection, subject, row)}
        {tools}
        onrun={runTool}
        textOpen={tab.text.open}
        {ontext}
      />
    </div>

    <div class="left-column">
      <TreeCard
        craft={tab.use ?? title}
        note={absent && tab.use !== null ? absentWords(tab.use) : null}
        {tree}
        selected={row?.id ?? pieceRow?.id ?? null}
        open={tab.treeOpen.open}
        ontoggle={(id, isOpen) => tab.treeOpen.set(id, isOpen)}
        bind:filter={tab.filter}
        onrow={pickRow}
        onopen={openRow}
        bind:width={treeWidth}
      />
      <JobCard jobs={session.jobs} onstop={(job) => session.stop(job)} />
    </div>

    {#if shown !== null && tree !== null && subject !== null}
      <div class="panel-place">
        <PanelCard
          title={subject.title}
          kind={subject.kind}
          {name}
          inside={subject.inside}
          group={tab.selection.group}
          gate={tab.selection.gate}
          picks={tab.selection.picks}
          craft={shown}
          {tree}
          scene={session.scene}
          references={session.references}
          layers={tab.layers}
          jobs={session.jobs}
          {groupState}
          piece={pieceView}
          onrow={pickCrumb}
          ontext={() => tab.text.goToSelected()}
          onclose={() => tab.selection.clear()}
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
        layers={tab.layers}
        references={session.references}
        bind:layersOpen
      />
    </div>

    {#if tab.text.open}
      <div class="text-place">
        <!-- made again for each tab: the card holds the editor of the text of its tab -->
        {#key tab}
          <TextCard
            craft={shown}
            {files}
            top={piece?.file ?? session.top}
            selection={tab.selection}
            focus={tab.text}
            {freeLeft}
            bind:width={textWidth}
          />
        {/key}
      </div>
    {/if}

    <div class="foot-place">
      <FootLine
        name={subject?.title ?? null}
        kind={subject?.kind ?? null}
        {place}
        piece={tab.use === null ? null : asWrittenWords(tab.use)}
        notice={tabs.gone.length === 0
          ? null
          : tabs.gone.map(goneWords).join("; ")}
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
     side) */
  .text-place {
    position: fixed;
    top: calc(var(--cards-top) + var(--view-bar-height) + var(--gap));
    bottom: var(--cards-bottom);
    right: var(--gap);
    display: flex;
    flex-direction: column;
    pointer-events: none;
  }
</style>
