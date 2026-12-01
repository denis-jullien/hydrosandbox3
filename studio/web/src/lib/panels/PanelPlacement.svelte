<script lang="ts">
  // The card of `Placement` in a piece tab (design 6.2 of the piece tabs): where the top file
  // places the piece. The group `use <name>` has the keys of the `use` entry (`file`, `at_m`,
  // `frame`, `mirror`), each with its text, its result and the file and the line that hold it,
  // as a link: the keys of one entry can be in two files, and each of them is a file of the top,
  // so the link goes to the craft tab and opens its text card at that line. A default has no
  // line. The group `Offset` has the origin of the piece in body axes, a result of the craft.
  // The group `In the craft` has, for each thing of the piece in the order of its tree, its
  // written name and the kind of its row (a joint and its servo can have one name), and the
  // final name of each copy as a link to the craft tab. With no craft the results are not
  // there; the texts stay. The page computes no number: each comes from the `craft` message
  // (`piece.placement`).
  //
  // The look is that of the other cards. A key row is a row of KeyRows.svelte: the key and its
  // text in the font of the files, the chip of the origin in its column, the place in the text
  // on a second line under the key (here a link: the font of the files, the accent). The offset
  // is a fact row (a name in the text font, a number in the font of the files). A row of `In
  // the craft` has the sign of its kind, and its links are names of things: the text font, the
  // accent, as a link to a thing in each other card.
  import Chip from "#lib/blocks/Chip.svelte";
  import Icon from "#lib/blocks/Icon.svelte";
  import type { Piece, PlacementKey, TreeNode } from "#lib/link/protocol.ts";
  import type { PanelState } from "./panel_state.svelte.ts";
  import PanelGroup from "./PanelGroup.svelte";
  import { kindText } from "./shell.ts";
  import { copiesOf, type Copy } from "./tabs.ts";
  import { formatNumber } from "./thing.ts";

  type Props = {
    piece: Piece;
    groupState: PanelState;
    /** Go to the craft tab and open its text card at `file`:`line`. */
    ontop: (file: string, line: number) => void;
    /** Go to the craft tab and select the thing `thing` of the craft. */
    oncopy: (thing: string) => void;
  };
  let { piece, groupState, ontop, oncopy }: Props = $props();

  /** The key of the small groups of this card. */
  const KIND = "placement";
  const isSmall = (id: string) => groupState.isSmall(KIND, id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall(KIND, id, small);

  /** The text of a result: a place as `x, y, z` (6 significant digits), else its words. */
  function resultText(result: unknown): string | null {
    if (result === null || result === undefined) return null;
    if (Array.isArray(result))
      return result.map((v) => formatNumber(Number(v))).join(", ");
    return String(result);
  }

  const keys = $derived(
    (["file", "at_m", "frame", "mirror"] as const).map((key) => ({
      key,
      entry: piece.placement[key] as PlacementKey<unknown>,
    })),
  );
  const offset = $derived(piece.placement.offset_m);
  /** Each thing of the piece with its copies in the craft, in the order of the rows of its
   *  tree (the row of the thing itself: its label and its kind). */
  const things = $derived.by(() => {
    const found: { id: string; name: string; kind: string; copies: Copy[] }[] =
      [];
    const walk = (nodes: readonly TreeNode[]) => {
      for (const node of nodes) {
        const id = node.thing;
        const own = id !== null && node.inside === null && node.group === null;
        if (own && !found.some((each) => each.id === id)) {
          const copies = copiesOf(piece, id);
          if (copies.length > 0)
            found.push({ id, name: node.label, kind: node.icon, copies });
        }
        walk(node.children);
      }
    };
    walk(piece.tree);
    return found;
  });
</script>

<PanelGroup
  id="use"
  title={`use ${piece.use}`}
  count={keys.length}
  bind:small={() => isSmall("use"), (on) => setSmall("use", on)}
>
  <ul class="place-rows">
    {#each keys as { key, entry } (key)}
      {@const result = resultText(entry.result)}
      {@const file = entry.file}
      {@const line = entry.line}
      <li class="place-row" data-key={key}>
        <span class="place-main">
          <span class="place-key">{key}</span>
          <span class="place-value">
            {entry.text ??
              ""}{#if result !== null && result !== entry.text}{" "}<span
                class="place-result"
              >
                = {result}
              </span>{/if}
          </span>
          {#if file !== null && line !== null}
            <span class="place-at">
              <button
                type="button"
                class="place-link"
                title="Show this line in the text of the craft tab"
                onclick={() => ontop(file, line)}
              >
                {file}:{line}
              </button>
            </span>
          {/if}
        </span>
        <span class="place-origin">
          {#if entry.origin !== "typed"}<Chip text={entry.origin} />{/if}
        </span>
      </li>
    {/each}
  </ul>
</PanelGroup>

<PanelGroup
  id="offset"
  title="Offset"
  bind:small={() => isSmall("offset"), (on) => setSmall("offset", on)}
>
  <p class="place-offset" data-offset title={offset?.join(", ")}>
    <span class="place-name">x, y, z (m, body axes)</span>
    <span class="place-value" class:place-wait={offset === null}>
      {offset === null
        ? "needs a craft that builds"
        : offset.map((v) => formatNumber(v)).join(", ")}
    </span>
  </p>
</PanelGroup>

{#if things.length > 0}
  <PanelGroup
    id="in-craft"
    title="In the craft"
    count={things.length}
    bind:small={() => isSmall("in-craft"), (on) => setSmall("in-craft", on)}
  >
    <ul class="copy-rows">
      {#each things as thing (thing.id)}
        <li class="copy-row" data-thing={thing.name}>
          <span class="copy-icon"><Icon name={thing.kind} /></span>
          <span class="copy-name">
            {thing.name}
            <span class="copy-kind">{kindText(thing.kind)}</span>
          </span>
          <span class="copy-links">
            {#each thing.copies as copy (copy.thing)}
              <button
                type="button"
                class="copy-link"
                title={`Select ${copy.name} in the craft tab`}
                onclick={() => oncopy(copy.thing)}
              >
                {copy.name}
              </button>
            {/each}
          </span>
        </li>
      {/each}
    </ul>
  </PanelGroup>
{/if}

<style>
  /* one grid for the rows of the keys (each row is a subgrid): the chips have one column, so
     the texts end at one line (as KeyRows.svelte) */
  .place-rows {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .place-row {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: subgrid;
    align-items: center;
    min-height: var(--row-height);
    padding: 0 2px;
  }
  .place-row + .place-row,
  .copy-row + .copy-row {
    border-top: 1px solid var(--hover-background);
  }
  /* the key at the left, its text at the right; a text with no room beside the key goes to
     the next line; the file and the line that hold the key are on a line of their own */
  .place-main {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    column-gap: 12px;
    min-width: 0;
    padding: 4px 0;
  }
  .place-key {
    color: var(--panel-muted);
    font-family: var(--font-numbers);
  }
  .place-value {
    flex: 1 1 auto;
    min-width: 0;
    overflow-wrap: anywhere;
    text-align: end;
    font-family: var(--font-numbers);
  }
  .place-result {
    color: var(--panel-muted);
    white-space: nowrap;
  }
  .place-at {
    flex: 1 0 100%;
  }
  .place-origin {
    display: flex;
    justify-content: flex-end;
    min-width: 0;
  }
  /* the offset: a name and a number, as a row of Computed */
  .place-offset {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    column-gap: 12px;
    box-sizing: border-box;
    min-height: var(--row-height);
    margin: 0;
    padding: 4px 2px;
  }
  .place-name {
    color: var(--panel-muted);
  }
  /* words in the place of the number: the text font, quiet */
  .place-wait {
    color: var(--panel-muted);
    font-family: var(--font);
  }
  .copy-rows {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* a thing of the piece: its sign, its written name and its kind; the names of its copies at
     the right, also when they go to the next line */
  .copy-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    column-gap: 8px;
    box-sizing: border-box;
    min-height: var(--row-height);
    padding: 4px 2px;
  }
  .copy-icon {
    display: inline-flex;
    color: var(--panel-muted);
  }
  .copy-kind {
    margin-left: 4px;
    color: var(--panel-muted);
  }
  .copy-links {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 2px 12px;
    margin-left: auto;
  }
  .place-link,
  .copy-link {
    color: var(--accent);
    cursor: pointer;
  }
  .place-link {
    font-family: var(--font-numbers);
  }
  .place-link:hover,
  .copy-link:hover {
    text-decoration: underline;
  }
  .place-link:focus-visible,
  .copy-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
</style>
