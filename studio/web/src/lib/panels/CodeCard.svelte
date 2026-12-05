<script lang="ts">
  // The code card at the right of the window, below the bar of the view. It is in the page only
  // while it is open (`focus.open`): F8, the switch of the ribbon, the tool Code, Show code and
  // an error on a line of the craft file open it (state/work.svelte.ts `CodeFocus`). It shows the
  // text of the craft file (`code`: after a load that failed, the text of that load, so that the
  // mark of the error is on the line that the person sees), read only, with the colours of Python
  // (code/editor.ts). The two ways between a thing and a line (code/lines.ts): a selection from
  // the tree or the view scrolls the line of the first selected thing that has one to the middle;
  // the cursor on a line selects each thing that the line declares (a line with no thing changes
  // nothing). A selection from the text marks its lines and does not scroll; a scroll selects
  // nothing. Each line of a selected thing has a mark; the line of an error has its mark, the
  // sign ✗ and the words of the error below it. A card that opens goes to the line of the
  // selected thing, or of the error that opened it.
  //
  // The card takes the height of the box that the page gives it; the editor takes the room
  // below the title (CSS, `fill` of the block Card). In a narrow window the card is narrower
  // (not below its least width) to keep some view between it and the cards at the left
  // (shell.ts `codeWidth`).
  import { onMount, untrack } from "svelte";
  import Card from "#lib/blocks/Card.svelte";
  import type { CodeEditor, Marks } from "#lib/code/editor.ts";
  import { errorLine, lineOf, thingsOnLine } from "#lib/code/lines.ts";
  import type { CodeMessage, ErrorMessage, Thing } from "#lib/link/protocol.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import { watchActs, type CodeFocus } from "#lib/state/work.svelte.ts";
  import { CODE_LEAST, codeWidth } from "./shell.ts";

  type Props = {
    /** The text of the craft file, or null before it comes. */
    code: CodeMessage | null;
    /** The error of the band, or null. */
    error: ErrorMessage | null;
    /** The things of the craft shown (the last good picture), or null before a craft. */
    things: Readonly<Record<string, Thing>> | null;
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
    things,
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
  /** The lines of the selected things that have one, and the error line with its words. */
  const marks = $derived<Marks>({
    lines:
      things === null
        ? []
        : selection.things.flatMap((key) => {
            const line = things[key]?.line ?? null;
            return line === null ? [] : [line];
          }),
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

  /** The person put the cursor on the line `line`: select each thing that it declares. */
  function cursor(line: number) {
    if (things === null) return;
    const keys = thingsOnLine(things, line);
    if (keys.length > 0) selection.select(keys, "text");
  }

  /** Scroll to the line of the error (`to` is `error`) or of the first selected thing that has
   *  a line; when that one has none, to the other. */
  function go(to: CodeFocus["to"]) {
    const selected = things === null ? null : lineOf(things, selection.things);
    const line = to === "error" ? (fault ?? selected) : (selected ?? fault);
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
    untrack(() => go(focus.to));
  });

  // Each pick in the tree or the view (also of the same thing again) scrolls to its line; a
  // selection from the text does not.
  watchActs(
    () => selection,
    (now) => {
      if (now.from === "tree" || now.from === "view") go("selection");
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
    line={code?.file ?? null}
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
