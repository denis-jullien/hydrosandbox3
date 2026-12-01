<script lang="ts">
  // The text card at the right of the window (design 12 of the page redesign). It is in the
  // page only while it is open (`focus.open`): the page opens it with the switch of the
  // ribbon, the key F8, `Show text`, or a fault. It has a tab for each file of its tab of the
  // page (each file of the session in the craft tab; the files of the piece, the piece file
  // first, in a piece tab) and its read-only text (text/editor.ts). It reads the craft in the
  // form of its tab (the things of the piece in a piece tab). It shows the selection of its tab
  // of the page: a
  // selection from the tree or the view opens the file of the first thing, scrolls its key to
  // the middle and marks it; a selection from the text marks it and does not scroll. The cursor in the
  // text selects the things of its key, or the group of a value with that value inside
  // (text/places.ts, `targetAt`). A card that opens goes to the line of the selected thing, of
  // the fault that opened it, or of a line that a link asked (`focus.line`). A fault that goes
  // (the errors are fixed) takes its line mark with it.
  //
  // Workbench.svelte makes the card again for each tab of the page. The card keeps the
  // selection and the text state of the tab that it was made for (also while it goes, when the
  // props already give the next tab). The open file and the place of each file are in the text
  // state of the tab: a card made again for a tab that it left opens its file at its place and
  // does not go to the line of the selection. The place of a file is its cursor (the selection
  // of the text) and its scroll only: a change of tab loses an open search and the folds.
  //
  // The card takes the height of the box that the page gives it; the editor takes the room
  // that the title and the tabs leave (CSS, `fill` of the block Card). In a narrow window the
  // card is shown narrower (not below its least width) to keep some view between it and the
  // cards at the left; the width that the person chose comes back when the window is wide
  // again.
  import { onMount, untrack } from "svelte";
  import Card from "#lib/blocks/Card.svelte";
  import Tabs from "#lib/blocks/Tabs.svelte";
  import type { CraftMessage, SessionFile } from "#lib/link/protocol.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import type { TextFocus } from "#lib/state/text.svelte.ts";
  import type { TextEditor } from "#lib/text/editor.ts";
  import { offsetOf, targetAt } from "#lib/text/places.ts";
  import { marksOf, tabsOf } from "#lib/text/shown.ts";
  import { GAP, VIEW_LEAST } from "./shell.ts";

  type Props = {
    /** The craft in the form of the tab, or null before a craft. */
    craft: CraftMessage | null;
    /** The files of the tab, in their order. */
    files: readonly SessionFile[];
    /** The first file of the tab (the top file, or the piece file). */
    top: string | null;
    selection: Selection;
    focus: TextFocus;
    /** The right edge of the cards at the left and the gap after them, CSS pixels. */
    freeLeft: number;
    /** The width that the person chose (the drag edge), CSS pixels. */
    width?: number;
  };
  let {
    craft,
    files,
    top,
    selection: selectionOfTab,
    focus: focusOfTab,
    freeLeft,
    width = $bindable(420),
  }: Props = $props();
  // the state of the tab of this card (see above)
  const selection = untrack(() => selectionOfTab);
  const focus = untrack(() => focusOfTab);

  /** The least width of the text card, CSS pixels. */
  const LEAST = 280;

  let innerWidth = $state(1600);
  const largest = $derived(
    Math.max(LEAST, innerWidth - freeLeft - GAP - VIEW_LEAST),
  );
  const drawn = $derived(Math.min(width, largest));

  let host: HTMLDivElement;
  /** The editor (not reactive: CodeMirror owns its state). */
  let editor: TextEditor | null = null;
  let ready = $state(false);

  const tabs = $derived(tabsOf(files, top));
  const shown = $derived(
    craft === null
      ? { marks: [], missing: [] }
      : marksOf(selection.things, craft.things, craft.places, files),
  );

  // CodeMirror is a chunk of its own (about 340 kB): the page and its view do not wait for
  // it, and a page whose text card stays closed does not load it
  onMount(() => {
    let gone = false;
    void import("#lib/text/editor.ts").then(({ TextEditor }) => {
      if (gone) return;
      editor = new TextEditor(host, cursor, focus.places);
      ready = true;
    });
    return () => {
      gone = true;
      editor?.dispose();
      editor = null;
      focus.shown = null; // a card that is not in the page shows no mark
    };
  });

  /** The person put the cursor at `offset` of the open file. */
  function cursor(offset: number) {
    const file = editor?.file;
    const text = files.find((f) => f.path === file)?.text;
    if (!craft || !file || text === undefined) return;
    selection.fromText(targetAt(file, offset, text, craft, craft.tree));
  }

  /** Open `path` when the session has it. */
  function open(path: string | null) {
    if (path !== null && editor?.show(path)) focus.file = path;
  }

  /** Mark the selection and the fault in the open file. `go`: first open the file of the
   *  fault or of the first selected thing, and scroll its line to the middle. */
  function show(go: boolean) {
    if (editor === null) return;
    const fault = focus.fault;
    const asked = focus.line;
    const { marks } = shown;
    if (go) open(fault?.file ?? asked?.file ?? marks[0]?.file ?? null);
    const active = focus.file;
    const here = marks.filter((m) => m.file === active);
    const error = fault !== null && fault.file === active ? fault.line : null;
    editor.mark({ things: here, error });
    if (go) {
      const text = files.find((f) => f.path === active)?.text;
      const at = fault
        ? fault.file === active
          ? fault.offset
          : null
        : asked
          ? asked.file === active && text !== undefined
            ? offsetOf(text, asked.line, 1)
            : null
          : marks[0]?.file === active
            ? marks[0].from
            : null;
      if (at !== null) editor.scrollTo(at);
    }
    focus.shown =
      here.length > 0 && active !== null
        ? { file: active, line: here[0].line }
        : null;
  }

  // The files of the session: a new text of a file replaces its state. The open file of the
  // tab opens; with none (or a file that went), the top file.
  $effect(() => {
    const now = files;
    if (!ready) return;
    untrack(() => {
      editor!.setFiles(now);
      const kept = focus.file;
      if (kept !== null && now.some((f) => f.path === kept)) open(kept);
      else open(tabs[0]?.id ?? null);
      show(false);
    });
  });

  // The selection, a new craft, and the asks of `focus`. Each pick in the tree or the view
  // (`selection.picks`, also of the same thing again) goes to the line; a selection from the
  // text and a new craft only mark. The first run is the open of the card: it goes to the
  // line (the ask that opened the card came before the card was in the page). A card made again
  // for a tab that had its file open (a change of tab) only marks: the file stays at its place.
  const back = focus.file !== null;
  let lastThings: readonly string[] = back ? selection.things : [];
  let lastAsked = back ? focus.asked : -1;
  let lastPicks = back ? selection.picks : 0;
  $effect(() => {
    const things = selection.things;
    const from = selection.from;
    const picks = selection.picks;
    const asked = focus.asked;
    void shown;
    void focus.fault; // a fault that goes takes its line mark with it
    if (!ready) return;
    untrack(() => {
      const changed = things !== lastThings || picks !== lastPicks;
      const picked = picks !== lastPicks;
      const ask = asked !== lastAsked;
      lastThings = things;
      lastPicks = picks;
      lastAsked = asked;
      if (changed && !ask) focus.clearFault();
      show(ask || (picked && from !== "text" && things.length > 0));
    });
  });

  // a card that opens again from small measures its editor
  $effect(() => {
    if (!focus.small) editor?.measure();
  });

  function choose(path: string) {
    open(path);
    show(false);
  }
</script>

<svelte:window bind:innerWidth />

<div class="text-side" data-panel="text">
  <Card
    title="Text"
    edge="left"
    fill
    onclose={() => focus.close()}
    bind:small={focus.small}
    bind:width={() => drawn, (w) => (width = w)}
    minWidth={LEAST}
    maxWidth={900}
  >
    <div class="text-head">
      <Tabs {tabs} value={focus.file} ariaLabel="files" onchange={choose} />
      {#if focus.fault}
        <p class="text-fault" role="status">
          <span class="fault-sign" aria-hidden="true">✗</span>
          {focus.fault.error.kind ?? "error"}: {focus.fault.error.message ?? ""}
          {#if focus.fault.file}({focus.fault.file}:{focus.fault.line}){/if}
        </p>
      {/if}
      {#each shown.missing as name (name)}
        <p class="text-missing">no line makes {name}</p>
      {/each}
    </div>
    <div class="editor-box" bind:this={host}></div>
  </Card>
</div>

<style>
  /* the card takes the height of this box; small, it is its title only */
  .text-side {
    flex: 1 1 auto;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    min-height: 0;
  }
  .text-head {
    flex: none;
    padding-bottom: 4px;
  }
  p {
    margin: 4px 0;
    font-size: var(--font-size-small);
  }
  .text-fault {
    color: var(--fault-text);
    overflow-wrap: anywhere;
  }
  .fault-sign {
    font-weight: 700;
  }
  .text-missing {
    color: var(--panel-muted);
  }
  /* the editor takes the room that the tabs leave in the body of the card */
  .editor-box {
    flex: 1 1 0;
    min-height: 120px;
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
    overflow: hidden;
  }
</style>
