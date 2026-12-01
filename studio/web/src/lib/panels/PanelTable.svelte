<script lang="ts">
  // The content of the panel card for a group (design 8 of the page redesign). The page reads
  // what the group holds from its rows in the tree; it has no list of group ids:
  // - rows that are gates (Mesh): the note of the group, then one row for each gate with its
  //   mark and its note (`<good> of <count> good`); a row selects its gate;
  // - a group whose node has a thing (Values: the server gives `top.values`, or the values
  //   thing of a piece): the table of its keys (name, text, result); the row of the place
  //   inside is marked; a row selects its value. In a piece tab a value has its file and
  //   line and the text that it replaces; a value of a file that is not of the piece (the top
  //   file) is a link to the craft tab (`ontop`);
  // - rows of places with no thing (Source files): name, and the file below it; a row selects
  //   its source;
  //   the source of the place inside has the things made from it, as links;
  // - another group: one row for each thing (name, kind, frame, mark); a row selects it.
  import Icon from "#lib/blocks/Icon.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import type {
    CraftMessage,
    PieceValue,
    ThingKey,
    TreeNode,
  } from "#lib/link/protocol.ts";
  import type { TabScene } from "#lib/view/tab_scene.ts";
  import KeyRows from "./KeyRows.svelte";
  import { kindText } from "./shell.ts";
  import { keyRows, madeFrom, tableOfGroup } from "./thing.ts";
  import { firstNode, hoverOf } from "./tree.ts";

  type Props = {
    /** The selected group (a key of the tree). */
    group: string;
    /** The place inside the group (the name of a value, a source), or null. */
    inside: string | null;
    tree: readonly TreeNode[];
    craft: CraftMessage;
    /** The scene of the active tab (view/tab_scene.ts). */
    scene: TabScene | null;
    /** Select the row `id` of the tree. */
    onrow: (id: string) => void;
    /** In a piece tab: its files, and the link of a value in a file that is not of the tab
     *  (go to the craft tab at `file`:`line`, with the value `value`); null in the craft tab
     *  (each file of the session). */
    away?: {
      files: readonly string[];
      ontop: (file: string, line: number, value: string) => void;
    } | null;
  };
  let {
    group,
    inside,
    tree,
    craft,
    scene,
    onrow,
    away = null,
  }: Props = $props();

  const top = $derived(
    firstNode(tree, (n) => n.group === group && n.inside === null),
  );
  const gates = $derived(top?.children.filter((n) => n.gate !== null) ?? []);
  const own = $derived(
    top?.thing == null ? null : (craft.things[top.thing] ?? null),
  );
  const places = $derived(
    top?.children.filter((n) => n.inside !== null && n.thing === null) ?? [],
  );
  const table = $derived(tableOfGroup(tree, craft, scene, group));
  const made = $derived(
    inside === null || own !== null ? [] : madeFrom(craft.things, inside),
  );

  /** The id of the row of the thing `thing` in the tree, or null. */
  const rowOf = (thing: string) =>
    firstNode(tree, (n) => n.thing === thing && n.inside === null)?.id ?? null;

  /** A click on the value `key` of the table: in a file of the tab, select its row; else go
   *  to the craft tab. */
  function pickValue(key: string) {
    // the values thing of a piece has `PieceValue` rows (protocol.ts)
    const keys: readonly (ThingKey | PieceValue)[] = own?.keys ?? [];
    const value = keys.find((k) => k.key === key);
    if (away !== null && value !== undefined && "line" in value)
      if (!away.files.includes(value.file))
        return away.ontop(value.file, value.line, key);
    pickPlace(key);
  }

  /** Select the row of the place `place` of this group. */
  function pickPlace(place: string) {
    const id = firstNode(
      tree,
      (n) => n.group === group && n.inside === place,
    )?.id;
    if (id !== undefined) onrow(id);
  }
</script>

{#if gates.length > 0}
  {#if top?.note}<p class="entry-note">{top.note}</p>{/if}
  <ul class="entry-rows gate-table">
    {#each gates as gate (gate.id)}
      <li>
        <button
          type="button"
          class="entry-row"
          data-row={gate.gate}
          title={hoverOf(gate) ?? undefined}
          onclick={() => onrow(gate.id)}
        >
          <span class="entry-mark"><Mark mark={gate.mark} /></span>
          <span class="entry-name" title={gate.label}>{gate.label}</span>
          <span class="entry-extra" title={gate.note ?? undefined}>
            {gate.note ?? ""}
          </span>
        </button>
      </li>
    {/each}
  </ul>
{:else if own !== null}
  <KeyRows rows={keyRows(own.keys)} marked={inside} onpick={pickValue} />
{:else if places.length > 0}
  <ul class="entry-rows place-table">
    {#each places as place (place.id)}
      <li
        class:entry-chosen={place.inside === inside}
        aria-current={place.inside === inside ? "true" : undefined}
      >
        <button
          type="button"
          class="entry-row"
          data-row={place.inside}
          onclick={() => onrow(place.id)}
        >
          <span class="entry-icon"><Icon name={place.icon} /></span>
          <span class="entry-name" title={place.label}>{place.label}</span>
          {#if place.note}<span class="entry-file">{place.note}</span>{/if}
        </button>
        {#if place.inside === inside}
          <div class="made-from">
            <span class="made-title">made from it:</span>
            {#each made as thing (thing)}
              {@const id = rowOf(thing)}
              {#if id !== null}
                <button
                  type="button"
                  class="made-link"
                  title={`Select ${thing}`}
                  onclick={() => onrow(id)}
                >
                  {thing}
                </button>
              {:else}
                <span>{thing}</span>
              {/if}
            {:else}
              <span class="made-none">no thing</span>
            {/each}
          </div>
        {/if}
      </li>
    {/each}
  </ul>
{:else}
  <ul class="entry-rows thing-table">
    <li class="entry-head" aria-hidden="true">
      <span></span>
      <span>name</span>
      <span>kind</span>
      <span>frame</span>
      <span></span>
    </li>
    {#each table as row (row.id)}
      <li>
        <button
          type="button"
          class="entry-row"
          data-row={row.name}
          onclick={() => onrow(row.id)}
        >
          <span class="entry-icon"><Icon name={row.kind} /></span>
          <span class="entry-name" title={row.name}>{row.name}</span>
          <span class="entry-kind">{kindText(row.kind)}</span>
          <span class="entry-frame" title={row.frame ?? undefined}>
            {row.frame ?? "–"}
          </span>
          <span class="entry-mark"><Mark mark={row.mark} /></span>
        </button>
      </li>
    {/each}
  </ul>
{/if}

<style>
  .entry-note {
    margin: 0 0 6px;
    color: var(--panel-muted);
  }
  /* one grid for all rows (each row is a subgrid): the columns line up */
  .entry-rows {
    display: grid;
    column-gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .gate-table {
    grid-template-columns: 14px minmax(0, 1fr) auto;
  }
  /* a source: its name, and its file on a second line (a path wraps; it is not cut) */
  .place-table {
    grid-template-columns: 16px minmax(0, 1fr);
  }
  .place-table .entry-row {
    padding: 4px 2px;
  }
  .entry-file {
    grid-column: 2;
    min-width: 0;
    overflow-wrap: anywhere;
    color: var(--panel-muted);
  }
  .thing-table {
    grid-template-columns: 16px minmax(0, 1fr) auto auto 14px;
  }
  .entry-rows > li,
  .entry-row {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: subgrid;
    align-items: center;
  }
  .entry-rows > li + li {
    border-top: 1px solid var(--hover-background);
  }
  .entry-row {
    min-height: var(--row-height);
    padding: 0 2px;
    border-radius: var(--control-radius);
    text-align: start;
    cursor: pointer;
  }
  .entry-row:hover {
    background: var(--hover-background);
  }
  .entry-row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  /* the chosen source: the chosen ground and a bar at its left (a shape, not a colour only) */
  .entry-chosen {
    background: var(--chosen-background);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  .entry-chosen .entry-row:hover {
    background: transparent;
  }
  .entry-head {
    min-height: 24px;
    color: var(--panel-muted);
    padding: 0 2px;
  }
  .entry-name,
  .entry-extra,
  .entry-frame {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .entry-extra,
  .entry-kind,
  .entry-frame {
    color: var(--panel-muted);
  }
  .gate-table .entry-extra {
    text-align: end;
  }
  .entry-file,
  .entry-frame {
    font-family: var(--font-numbers);
  }
  .entry-icon,
  .entry-mark {
    display: inline-flex;
  }
  .entry-icon {
    color: var(--panel-muted);
  }
  .made-from {
    grid-column: 1 / -1;
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 10px;
    padding: 2px 2px 6px 26px;
  }
  .made-title,
  .made-none {
    color: var(--panel-muted);
  }
  .made-link {
    font-family: var(--font-numbers);
    color: var(--accent);
    cursor: pointer;
  }
  .made-link:hover {
    text-decoration: underline;
  }
  .made-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
</style>
