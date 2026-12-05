<script lang="ts">
  // The code card at the right of the window, below the bar of the view. It is in the page only
  // while it is open (`focus.open`): F8, the switch of the ribbon, the tool Code, Show code and
  // an error on a line of the craft file open it (state/work.svelte.ts `CodeFocus`). It shows the
  // text of the craft file (`code`: after a load that failed, the text of that load, so that the
  // mark of the error is on the line that the person sees), read only, with the colours of Python
  // (code/editor.ts). The two ways between a thing and a line (code/lines.ts, code/calls.ts): a
  // selection from the tree or the view scrolls the line of the first selected thing that has
  // one to the middle (a pick with no line does not scroll); the cursor on a line selects each
  // thing that the line declares, or else the things of the nearest call around the cursor
  // whose first line declares things (a line in no such call changes nothing). A selection from
  // the text marks its lines and does not scroll; a scroll selects nothing. Each line of the
  // call of a selected thing has a mark; the line of an error has its mark, the sign ✗ and the
  // words of the error below it. A card that opens goes to the line of the selected thing, or of
  // the error that opened it.
  //
  // The lines of the things are true only while the craft was made from the text shown
  // (`isCurrent`): after a load that failed, and between a new text and its craft, the card has
  // no mark of a thing, the cursor selects nothing and a pick does not scroll; the mark of the
  // error stays, and the line of the title says that the marks come back.
  //
  // The card takes the height of the box that the page gives it; the editor takes the room
  // below the title (CSS, `fill` of the block Card). In a narrow window the card is narrower
  // (not below its least width) to keep some view between it and the cards at the left
  // (shell.ts `codeWidth`).
  import { onMount, untrack } from "svelte";
  import Card from "#lib/blocks/Card.svelte";
  import type { CodeEditor, Marks } from "#lib/code/editor.ts";
  import {
    cardLine,
    cursorThings,
    errorLine,
    isCurrent,
    lineOf,
    markedLines,
  } from "#lib/code/lines.ts";
  import type {
    CodeMessage,
    CraftMessage,
    ErrorMessage,
  } from "#lib/link/protocol.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import { watchActs, type CodeFocus } from "#lib/state/work.svelte.ts";
  import { CODE_LEAST, codeWidth } from "./shell.ts";

  type Props = {
    /** The text of the craft file, or null before it comes. */
    code: CodeMessage | null;
    /** The error of the band, or null. */
    error: ErrorMessage | null;
    /** The craft shown (the last good picture), or null before a craft. */
    craft: CraftMessage | null;
    selection: Selection;
    focus: CodeFocus;
    /** The right edge of the cards at the left and the gap after them, CSS pixels. */
    freeLeft: number;
    /** The width that the person chose (the drag edge), CSS pixels. */
    width?: number;
  };
  let {
    code,
    error,
    craft,
    selection,
    focus,
    freeLeft,
    width = $bindable(420),
  }: Props = $props();

  let innerWidth = $state(1600);
  const drawn = $derived(codeWidth(width, innerWidth, freeLeft));

  let host: HTMLDivElement;
  /** The editor (not reactive: CodeMirror owns its state). */
  let editor: CodeEditor | null = null;
  let ready = $state(false);

  /** The line of the error in the text, or null. */
  const fault = $derived(errorLine(error, code));
  /** True when the craft was made from the text shown: its lines are the lines of the text. */
  const current = $derived(isCurrent(craft, code));
  /** The lines of the selected things that have one (none while the craft is not of the text
   *  shown), and the error line with its words. */
  const marks = $derived<Marks>({
    lines: markedLines(craft, code, selection.things),
    error:
      fault === null || error === null
        ? null
        : { line: fault, words: `${error.kind}: ${error.message}` },
  });

  // CodeMirror is a chunk of its own: the page and its view do not wait for it, and a page
  // whose code card stays closed does not load it
  onMount(() => {
    let gone = false;
    void import("#lib/code/editor.ts").then(({ CodeEditor }) => {
      if (gone) return;
      editor = new CodeEditor(host, cursor);
      ready = true;
    });
    return () => {
      gone = true;
      editor?.dispose();
      editor = null;
    };
  });

  /** The person put the cursor on a line: `lines` is that line, then the first line of each
   *  call around the cursor. Select the things of the first of them that declares things. */
  function cursor(lines: number[]) {
    const keys = cursorThings(craft, code, lines);
    if (keys.length > 0) selection.select(keys, "text");
  }

  /** Scroll to the line of the error (`to` is `error`) or of the first selected thing that has
   *  a line (none while the craft is not of the text shown). An ask of the page (`asked`) goes
   *  to the other line when that one has none; a pick goes only to the line of the thing. */
  function go(to: CodeFocus["to"], asked: boolean) {
    const selected =
      craft === null || !current
        ? null
        : lineOf(craft.things, selection.things);
    const line =
      to === "error"
        ? (fault ?? selected)
        : asked
          ? (selected ?? fault)
          : selected;
    if (line !== null) editor?.scrollToLine(line);
  }

  // The text: a new digest only (code/editor.ts). (The effects run in this order: the text,
  // then its marks, then the scroll.)
  $effect(() => {
    const now = code;
    if (!ready || now === null) return;
    untrack(() => editor?.setCode(now));
  });

  $effect(() => {
    const now = marks;
    if (!ready) return;
    untrack(() => editor?.mark(now));
  });

  // The open of the card (its first run with the editor) and each ask of `focus` go to the line.
  let asked: number | null = null;
  $effect(() => {
    const now = focus.asked;
    if (!ready || now === asked) return;
    asked = now;
    untrack(() => go(focus.to, true));
  });

  // Each pick in the tree or the view (also of the same thing again) scrolls to its line; a
  // selection from the text does not.
  watchActs(
    () => selection,
    (now) => {
      if (now.from === "tree" || now.from === "view") go("selection", false);
    },
  );

  // a card that opens again from small measures its editor
  $effect(() => {
    if (!focus.small) editor?.measure();
  });
</script>

<svelte:window bind:innerWidth />

<div class="code-side" data-panel="code">
  <Card
    title="Code"
    line={cardLine(craft, code)}
    edge="left"
    fill
    onclose={() => focus.close()}
    bind:small={focus.small}
    bind:width={() => drawn, (w) => (width = w)}
    minWidth={CODE_LEAST}
    maxWidth={900}
  >
    {#if code === null}
      <p class="code-words">waiting for the craft file</p>
    {/if}
    <div class="editor-box" bind:this={host}></div>
  </Card>
</div>

<style>
  /* the card takes the height of this box; small, it is its title only */
  .code-side {
    flex: 1 1 auto;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    min-height: 0;
  }
  .code-words {
    margin: 4px 0;
    color: var(--panel-muted);
  }
  /* the editor takes the room that the title leaves in the body of the card */
  .editor-box {
    flex: 1 1 0;
    min-height: 120px;
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
    overflow: hidden;
  }
</style>
