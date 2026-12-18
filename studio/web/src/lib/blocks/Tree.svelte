<script lang="ts" module>
  export type { Row } from "./tree_keys.ts";
</script>

<script lang="ts">
  // The tree of the page, a component of our own (design 7.2 of the page redesign): each row
  // has the icon of its kind, its name and, only when there is something to say, the mark of
  // its state at the right. A header row (a section) shows its name in capitals with a
  // chevron; it opens and closes and is not selected. A group row (its icon is `group`) draws
  // no icon: its name, a little heavier, is the heading of its rows. A row is `--row-height`
  // high. A name that does not fit ends with an ellipsis; the hover text of the row has the
  // full name, then the word of the mark and the note. Thin lines show which rows are below a
  // row.
  //
  // The roles and the keys are those of the WAI-ARIA tree: `tree`, `treeitem`, `group`,
  // `aria-level`, `aria-expanded`, `aria-selected`; one row is in the tab order and the arrow
  // keys move the focus (tree_keys.ts). A row and the group of its children are siblings (the
  // text of a row is its own name only); `aria-owns` puts the group below its row.
  //
  // A click on a row selects it, and opens it when it is closed and has rows below it; it
  // never closes it (a click to select an open group does not hide its rows). The chevron of
  // a row opens and closes it. A click on a header opens or closes it (a header is not
  // selected). Enter and the space key select a row and do not open or close it; the arrow
  // keys do that. A double click on a row that is not a header gives it to `onopen` (a row of
  // SOURCES opens the tab of its file); its second click does not select the row again. The page
  // owns the open rows and the selection.
  //
  // A row of SOURCES has an eye before its icon (`Row.eye`): a click on it shows or hides the
  // things of the row in the view (`oneye`) and does not select the row. Its name says its
  // state ("shown in the view", "hidden in the view"); its hover text says what a click does.
  // It is out of the tab order: the row is the one stop of the tree. So the row has the keys
  // of the eye (tree_keys.ts, `EYE_KEYS`): V shows or hides its things, O opens the tab of its
  // file; the row says its keys (`aria-keyshortcuts`) and the state of its eye (its
  // description). A file that a part is built from has the mark ▣ after its name
  // (`Row.built`). A row can have a short quiet text after its name (`Row.after`: the state
  // word or the count of a row of LIVE); it is hidden from a screen reader, because the hover
  // text and the description of the row already say it.
  //
  // The selected row scrolls into view one time when the selection changes or comes to show.
  // When the open rows or the rows change, it stays in view if it was in view. A scroll of the
  // person is never undone: a row that the person scrolled away from stays away.
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";
  import { tick, untrack } from "svelte";
  import Icon from "./Icon.svelte";
  import Mark from "./Mark.svelte";
  import { EYE_KEYS, moveOf, shownIds, type Row } from "./tree_keys.ts";

  type Props = {
    rows: Row[];
    /** The ids of the open rows. */
    open: ReadonlySet<string>;
    /** The id of the selected row, or null. */
    selected: string | null;
    /** The name of the tree for a screen reader. */
    label: string;
    ontoggle: (id: string, open: boolean) => void;
    onselect: (id: string) => void;
    /** A double click on the row `id` (`byKey` false), or its key O (`byKey` true). */
    onopen?: (id: string, byKey: boolean) => void;
    /** A click on the eye of the row `id`: `on` is the new state. */
    oneye?: (id: string, on: boolean) => void;
  };
  let {
    rows,
    open,
    selected,
    label,
    ontoggle,
    onselect,
    onopen,
    oneye,
  }: Props = $props();
  const uid = $props.id();

  let host: HTMLDivElement;
  /** The row that had the focus last. */
  let focus = $state<string | null>(null);

  const shown = $derived(shownIds(rows, open));
  /** The one row in the tab order: the row of the focus, else the selected row, else the
   *  first row. */
  const tabbed = $derived(
    focus !== null && shown.includes(focus)
      ? focus
      : selected !== null && shown.includes(selected)
        ? selected
        : (shown[0] ?? null),
  );
  /** The selected row when it shows (no row above it is closed). */
  const selectedShown = $derived(
    selected !== null && shown.includes(selected) ? selected : null,
  );

  const elementOf = (id: string): HTMLElement | null =>
    [...host.querySelectorAll<HTMLElement>("[data-row]")].find(
      (element) => element.dataset.row === id,
    ) ?? null;

  /** The box that scrolls the tree, with the part of the window in which a row shows: from
   *  `top` to `bottom`. The row keeps its `scroll-margin-top` free at the top (a parent sets
   *  `--tree-top` to the height of what stays at the top of the box, as a filter). */
  function viewOf(
    row: HTMLElement,
  ): { box: HTMLElement; top: number; bottom: number } | null {
    let box = row.parentElement;
    while (box !== null && !/auto|scroll/.test(getComputedStyle(box).overflowY))
      box = box.parentElement;
    if (box === null) return null;
    const view = box.getBoundingClientRect();
    const top = view.top + parseFloat(getComputedStyle(row).scrollMarginTop);
    return { box, top, bottom: view.bottom };
  }

  /** True when a part of the row shows in the box that scrolls the tree. */
  function inView(row: HTMLElement): boolean {
    const view = viewOf(row);
    const at = row.getBoundingClientRect();
    return view === null || (at.bottom > view.top && at.top < view.bottom);
  }

  /** Bring the row into view. Only the box that scrolls the tree moves, not the page around
   *  it. */
  function intoView(row: HTMLElement) {
    const view = viewOf(row);
    if (view === null) return;
    const at = row.getBoundingClientRect();
    if (at.top < view.top) view.box.scrollTop -= view.top - at.top;
    else if (at.bottom > view.bottom)
      view.box.scrollTop += at.bottom - view.bottom;
  }

  /** The selected row that the last change showed, and if it was in view just before the
   *  rows of this change were drawn. */
  let shownBefore: string | null = null;
  let inViewBefore = false;

  $effect.pre(() => {
    void [rows, open, selectedShown];
    inViewBefore = untrack(() => {
      const row = shownBefore === null || !host ? null : elementOf(shownBefore);
      return row !== null && inView(row);
    });
  });

  // One scroll for each change of the selection, of the open rows or of the rows. A new
  // selected row always comes into view. The same selected row comes back into view only if
  // it was in view before the change (rows above it opened or came): if the person scrolled
  // away from it, it stays away.
  $effect(() => {
    void [rows, open];
    const id = selectedShown;
    const row = id === null ? null : elementOf(id);
    if (row !== null && (id !== shownBefore || inViewBefore)) intoView(row);
    shownBefore = id;
  });

  const hoverOf = (row: Row): string =>
    row.hover === null ? row.label : `${row.label}\n${row.hover}`;

  function toggle(row: Row) {
    if (row.children.length > 0) ontoggle(row.id, !open.has(row.id));
  }

  /** A click on `row`; `clicks` is the count of the clicks of the person (`MouseEvent.detail`):
   *  the second click of a double click selects nothing again (the first one did). */
  function click(row: Row, clicks: number) {
    focus = row.id;
    if (row.header) return toggle(row);
    if (clicks > 1) return;
    if (row.children.length > 0 && !open.has(row.id)) ontoggle(row.id, true);
    onselect(row.id);
  }

  function key(event: KeyboardEvent) {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const from =
      (event.target as HTMLElement).closest<HTMLElement>("[data-row]")?.dataset
        .row ?? null;
    const move = moveOf(rows, open, from, event.key, event.repeat);
    if (move.focus === null) return; // not a key of the tree
    event.preventDefault();
    if (move.toggle !== null) ontoggle(move.toggle.id, move.toggle.open);
    if (move.select !== null) onselect(move.select);
    if (move.eye !== null) oneye?.(move.eye.id, move.eye.on);
    if (move.open !== null) onopen?.(move.open, true);
    const to = move.focus;
    focus = to;
    if (to !== from) void tick().then(() => elementOf(to)?.focus());
  }
</script>

{#snippet list(items: Row[], level: number, path: string)}
  {#each items as row, k (row.id)}
    {@const branch = row.children.length > 0}
    {@const isOpen = branch && open.has(row.id)}
    {@const group = `${uid}-${path}${k}`}
    <!-- the keys are on the tree: a key of a row comes to it -->
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <div
      class="row"
      class:header={row.header}
      class:heading={row.icon === "group"}
      class:selected={row.id === selected}
      role="treeitem"
      aria-level={level}
      aria-expanded={branch ? isOpen : undefined}
      aria-selected={row.header ? undefined : row.id === selected}
      aria-owns={isOpen ? group : undefined}
      aria-label={row.label}
      aria-describedby={[
        ...(row.mark === null ? [] : [`${group}-mark`]),
        ...(row.eye === null ? [] : [`${group}-eye`]),
      ].join(" ") || undefined}
      aria-keyshortcuts={row.eye === null ? undefined : EYE_KEYS}
      title={hoverOf(row)}
      tabindex={row.id === tabbed ? 0 : -1}
      data-row={row.id}
      style:--depth={Math.max(0, level - 2)}
      onclick={(event) => click(row, event.detail)}
      ondblclick={() => {
        if (!row.header) onopen?.(row.id, false);
      }}
      onfocus={() => (focus = row.id)}
    >
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <span
        class="twisty"
        class:open={isOpen}
        aria-hidden="true"
        onclick={(event) => {
          if (!branch) return;
          event.stopPropagation();
          focus = row.id;
          toggle(row);
        }}
      >
        {#if branch}<ChevronRightIcon />{/if}
      </span>
      {#if row.eye !== null}
        <!-- the row says the state of its eye: the row has the focus, not the eye -->
        <span class="eye-words" id={`${group}-eye`}>
          {row.eye ? "shown in the view" : "hidden in the view"}
        </span>
        <button
          type="button"
          class="eye"
          class:eye-off={!row.eye}
          aria-label={`${row.label}: ${row.eye ? "shown" : "hidden"} in the view`}
          title={row.eye
            ? `Hide ${row.label} in the view`
            : `Show ${row.label} in the view`}
          tabindex="-1"
          data-eye={row.id}
          onclick={(event) => {
            event.stopPropagation();
            oneye?.(row.id, !row.eye);
          }}
          ondblclick={(event) => event.stopPropagation()}
        >
          <Icon name={row.eye ? "eye" : "eye_off"} />
        </button>
      {/if}
      {#if !row.header && row.icon !== "group"}<Icon name={row.icon} />{/if}
      <span class="label">{row.label}</span>
      {#if row.after !== undefined && row.after !== null}
        <span class="after" aria-hidden="true" data-after>{row.after}</span>
      {/if}
      {#if row.built}
        <span class="built" title="a part is built from this file" data-built>
          ▣
        </span>
      {/if}
      {#if row.mark !== null}
        <!-- the row is described by its mark: a screen reader says the word after the name -->
        <span class="state" id={`${group}-mark`}>
          <Mark mark={row.mark} word={row.hover} />
        </span>
      {/if}
    </div>
    {#if isOpen}
      <div
        class="child-rows"
        class:guide={level >= 2}
        role="group"
        id={group}
        style:--depth={Math.max(0, level - 2)}
      >
        {@render list(row.children, level + 1, `${path}${k}-`)}
      </div>
    {/if}
  {/each}
{/snippet}

<!-- the rows take the focus, not the tree: one row is in the tab order -->
<!-- svelte-ignore a11y_interactive_supports_focus -->
<div
  class="tree"
  role="tree"
  aria-label={label}
  bind:this={host}
  onkeydown={key}
>
  {@render list(rows, 1, "")}
</div>

<style>
  .tree {
    /* the space at the left of a row, and the step of a level */
    --pad: 8px;
    --step: 16px;
    font-size: var(--font-size);
    line-height: var(--line-height);
    user-select: none;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 6px;
    box-sizing: border-box;
    height: var(--row-height);
    padding-left: calc(var(--pad) + var(--depth) * var(--step));
    padding-right: 10px;
    scroll-margin-top: var(--tree-top, 0px);
    color: var(--panel-text);
    cursor: default;
    /* the icon of the kind is quieter than the name */
    --icon-colour: var(--panel-muted);
  }
  .row:hover {
    background: var(--hover-background);
  }
  /* the selected row: the chosen ground and a bar at its left (a shape, not a colour only) */
  .row.selected {
    background: var(--chosen-background);
    box-shadow: inset 2px 0 0 var(--accent);
    font-weight: 500;
    --icon-colour: var(--accent);
  }
  .row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .row > :global(.icon) {
    color: var(--icon-colour);
  }
  .twisty {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 100%;
    margin-right: -2px;
    color: var(--panel-muted);
  }
  .twisty :global(svg) {
    width: 14px;
    height: 14px;
    transition: transform 100ms ease-out;
  }
  .twisty.open :global(svg) {
    transform: rotate(90deg);
  }
  .state {
    display: inline-flex;
    flex: none;
  }
  /* the eye of a row of SOURCES: a quiet sign, the text colour under the pointer; an eye that
     is off is lighter and has its line through it (not a colour only) */
  .eye {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    margin: 0 -2px;
    border-radius: var(--control-radius);
    color: var(--panel-text);
    cursor: pointer;
    --icon-size: 15px;
  }
  .eye.eye-off {
    color: var(--panel-muted);
  }
  /* the words of the state of the eye: for a screen reader only */
  .eye-words {
    position: absolute;
    width: 1px;
    height: 1px;
    margin: -1px;
    padding: 0;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
    border: 0;
  }
  .eye:hover {
    background: var(--panel-border);
  }
  .built {
    flex: none;
    color: var(--panel-muted);
  }
  /* the quiet text after the name: it takes the room that the name leaves; when the row is too
     narrow, the name and the text both give room (each by its width) and a cut text ends with an
     ellipsis. The hover text of the row has the whole text (panels/tree.ts `hoverOf`). In a
     header row it keeps its own case and weight */
  .after {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--panel-muted);
    font-size: var(--font-size-small);
    font-weight: 400;
    letter-spacing: normal;
    text-transform: none;
  }
  .label {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* a group: no icon; its name is the heading of its rows */
  .row.heading {
    font-weight: 500;
  }
  /* a section: its name in capitals, a rule above it but for the first */
  .row.header {
    margin-top: 4px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  .tree > .row.header:first-child {
    margin-top: 0;
  }
  .child-rows + .row.header,
  .row.header + .row.header {
    border-top: 1px solid var(--panel-border);
    height: calc(var(--row-height) + 5px);
    padding-top: 4px;
  }
  /* the line of the rows below a row: below the chevron of that row */
  .child-rows {
    position: relative;
  }
  .child-rows.guide::before {
    content: "";
    position: absolute;
    top: 0;
    bottom: 3px;
    left: calc(var(--pad) + var(--depth) * var(--step) + 7.5px);
    width: 1px;
    background: var(--panel-border);
    pointer-events: none;
  }
  @media (prefers-reduced-motion: reduce) {
    .twisty :global(svg) {
      transition: none;
    }
  }
</style>
