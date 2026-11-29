<script lang="ts">
  // The text panel at the right of the window (design 9.1, 9.4): a tab for each file of the
  // session and its read-only text (text/editor.ts). It shows the one selection of the page:
  // a selection from the tree or the view opens the file of the first thing, scrolls its key
  // to the middle and marks it; a selection from the text marks it and does not scroll. The
  // cursor in the text selects the things of its key (text/places.ts, `thingsAt`). `Show text`
  // and a click on a group with an error ask through `focus` (state/text.svelte.ts).
  import { onMount, untrack } from "svelte";
  import Card from "#lib/blocks/Card.svelte";
  import Tabs from "#lib/blocks/Tabs.svelte";
  import type { Session } from "#lib/link/session.svelte.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import type { TextFocus } from "#lib/state/text.svelte.ts";
  import type { TextEditor } from "#lib/text/editor.ts";
  import { thingsAt } from "#lib/text/places.ts";
  import { marksOf, tabsOf } from "#lib/text/shown.ts";

  type Props = {
    session: Session;
    selection: Selection;
    focus: TextFocus;
    /** The largest height of the body of the panel, CSS pixels. */
    height: number;
    minWidth?: number;
    width?: number;
  };
  let {
    session,
    selection,
    focus,
    height,
    minWidth = 280,
    width = $bindable(420),
  }: Props = $props();

  let host: HTMLDivElement;
  /** The editor (not reactive: CodeMirror owns its state). */
  let editor: TextEditor | null = null;
  let ready = $state(false);
  /** The path of the open file. */
  let active = $state<string | null>(null);
  let headHeight = $state(0);

  const tabs = $derived(tabsOf(session.files, session.top));
  const shown = $derived(
    session.craft === null
      ? { marks: [], missing: [] }
      : marksOf(
          selection.things,
          session.craft.things,
          session.craft.places,
          session.files,
        ),
  );

  // CodeMirror is a chunk of its own (about 340 kB): the page and its view do not wait for it
  onMount(() => {
    let gone = false;
    void import("#lib/text/editor.ts").then(({ TextEditor }) => {
      if (gone) return;
      editor = new TextEditor(host, cursor);
      ready = true;
    });
    return () => {
      gone = true;
      editor?.dispose();
      editor = null;
    };
  });

  /** The person put the cursor at `offset` of the open file. */
  function cursor(offset: number) {
    const craft = session.craft;
    const file = editor?.file;
    const text = session.files.find((f) => f.path === file)?.text;
    if (!craft || !file || text === undefined) return;
    selection.fromText(
      thingsAt(file, offset, text, craft.places, craft.things),
    );
  }

  /** Open `path` when the session has it. */
  function open(path: string | null) {
    if (path !== null && editor?.show(path)) active = path;
  }

  /** Mark the selection and the fault in the open file. `go`: first open the file of the
   *  fault or of the first selected thing, and scroll its line to the middle. */
  function show(go: boolean) {
    if (editor === null) return;
    const fault = focus.fault;
    const { marks } = shown;
    if (go) open(fault?.file ?? marks[0]?.file ?? null);
    const here = marks.filter((m) => m.file === active);
    const error = fault !== null && fault.file === active ? fault.line : null;
    editor.mark({ things: here, error });
    if (go) {
      const at = fault
        ? fault.file === active
          ? fault.offset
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

  // The files of the session: a new text of a file replaces its state; the top file opens.
  $effect(() => {
    const files = session.files;
    if (!ready) return;
    untrack(() => {
      editor!.setFiles(files);
      if (active === null || !files.some((f) => f.path === active))
        open(tabs[0]?.id ?? null);
      show(false);
    });
  });

  // The selection, a new craft, and the asks of `focus`. Each pick in the tree or the view
  // (`selection.picks`, also of the same thing again) goes to the line; a selection from the
  // text and a new craft only mark.
  let lastThings: readonly string[] = [];
  let lastAsked = 0;
  let lastPicks = 0;
  $effect(() => {
    const things = selection.things;
    const from = selection.from;
    const picks = selection.picks;
    const asked = focus.asked;
    void shown;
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

  // a panel that opens again measures its editor
  $effect(() => {
    if (!focus.small) editor?.measure();
  });

  function choose(path: string) {
    open(path);
    show(false);
  }
</script>

<div data-panel="text">
  <Card
    title="Text"
    edge="left"
    bind:small={focus.small}
    bind:width
    {minWidth}
    maxWidth={900}
  >
    <div class="head" bind:offsetHeight={headHeight}>
      <Tabs {tabs} value={active} ariaLabel="files" onchange={choose} />
      {#if focus.fault}
        <p class="fault" role="status">
          <span class="sign" aria-hidden="true">✗</span>
          {focus.fault.error.kind ?? "error"}: {focus.fault.error.message ?? ""}
          {#if focus.fault.file}({focus.fault.file}:{focus.fault.line}){/if}
        </p>
      {/if}
      {#each shown.missing as name (name)}
        <p class="missing">no line makes {name}</p>
      {/each}
    </div>
    <div
      class="editor"
      bind:this={host}
      style:height={`${Math.max(120, height - headHeight)}px`}
    ></div>
  </Card>
</div>

<style>
  .head {
    padding-bottom: 4px;
  }
  p {
    margin: 4px 0;
    font-size: var(--font-size-small);
  }
  .fault {
    color: var(--fault-text);
    overflow-wrap: anywhere;
  }
  .sign {
    font-weight: 700;
  }
  .missing {
    color: var(--panel-muted);
  }
  .editor {
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
    overflow: hidden;
  }
</style>
