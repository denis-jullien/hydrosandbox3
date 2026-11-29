<script lang="ts">
  // The panel card, beside the tree (design 8 of the page redesign). It is in the page only
  // when the selection is not empty; its close button clears the selection. For a thing it
  // shows its name and the word `selected`, the note of a copy of a mirrored piece, its place
  // `file:line`, its facts (a part, a frame, a reference) and its keys with their values (a
  // default has the word `default`). For a group or a gate it shows its title only: a later
  // task fills it. The actions of the thing (Show text, Isolate, Fit) are in the ribbon.
  import Card from "#lib/blocks/Card.svelte";
  import type { Place, SceneMessage, Thing } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import { placeOf } from "#lib/text/places.ts";
  import {
    displayName,
    frameFacts,
    keyRows,
    partFacts,
    referenceFacts,
    type Fact,
  } from "./thing.ts";

  type Props = {
    /** The name of the selected thing, group or gate. */
    title: string;
    /** The kind of the thing, or the kind of the row (`group`, `gate`). */
    kind: string | null;
    /** The key of the selected thing in `things`; null for a group or a gate. */
    name: string | null;
    things: Readonly<Record<string, Thing>>;
    places: readonly Place[];
    scene: SceneMessage | null;
    references: ReadonlyMap<string, ReferenceData>;
    /** The close button: clear the selection. */
    onclose: () => void;
    small?: boolean;
    width?: number;
  };
  let {
    title,
    kind,
    name,
    things,
    places,
    scene,
    references,
    onclose,
    small = $bindable(false),
    width = $bindable(340),
  }: Props = $props();

  const thing = $derived(name === null ? null : (things[name] ?? null));
  const place = $derived(name === null ? null : placeOf(name, things, places));
  const facts = $derived(name === null ? [] : factsOf(name));
  const keys = $derived(thing === null ? [] : keyRows(thing.keys));

  function factsOf(key: string): Fact[] | string {
    const shown = displayName(key);
    if (key.startsWith("frames.")) {
      const frame = scene?.frames.find((f) => f.name === shown);
      return frame ? frameFacts(frame) : "the scene has no such frame";
    }
    if (key.startsWith("references.")) {
      const data = references.get(shown);
      return data ? referenceFacts(data.message) : "◷ waiting for its file";
    }
    const part = scene?.parts.find((p) => p.name === key);
    return part ? partFacts(part) : [];
  }
</script>

<div class="panel-card" data-panel="selection">
  <Card
    {title}
    {kind}
    {onclose}
    bind:small
    bind:width
    minWidth={240}
    maxWidth={600}
  >
    {#if thing !== null}
      <p class="thing-selected">
        <span class="thing-sign" aria-hidden="true">●</span>
        selected: <strong>{title}</strong>, {thing.kind}
      </p>
      {#if thing.note}<p class="thing-note">{thing.note}</p>{/if}
      <p class="thing-place">
        {place ? `${place.file}:${place.line}` : `${thing.file} (no line)`}
      </p>

      {#if typeof facts === "string"}
        <p class="thing-wait">{facts}</p>
      {:else if facts.length > 0}
        <dl class="thing-facts">
          {#each facts as fact, k (k)}
            <dt>{fact.name}</dt>
            <dd title={fact.full}>{fact.text}</dd>
          {/each}
        </dl>
      {/if}

      {#if keys.length > 0}
        <table class="thing-keys">
          <caption>keys</caption>
          <tbody>
            {#each keys as row (row.key)}
              <tr>
                <th scope="row">{row.key}</th>
                <td>{row.text}</td>
                <td class="key-origin">{row.mark ?? ""}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    {/if}
  </Card>
</div>

<style>
  /* the card is not higher than this box: its body scrolls */
  .panel-card {
    flex: 0 1 auto;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  p {
    margin: 4px 0;
    overflow-wrap: anywhere; /* a long name wraps; it does not go out of the card */
  }
  .thing-sign {
    color: var(--accent);
  }
  .thing-note,
  .thing-place,
  .thing-wait {
    color: var(--panel-muted);
  }
  .thing-facts {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: 2px 10px;
    margin: 8px 0;
  }
  dt {
    color: var(--panel-muted);
  }
  dd {
    margin: 0;
    overflow-wrap: anywhere;
    font-variant-numeric: tabular-nums;
  }
  .thing-keys {
    width: 100%;
    border-collapse: collapse;
    margin: 8px 0 0;
  }
  caption {
    text-align: start;
    font-weight: 600;
    padding-bottom: 2px;
  }
  .thing-keys th,
  .thing-keys td {
    overflow-wrap: anywhere; /* a long value wraps; it is not cut */
    padding: 2px 6px 2px 0;
    text-align: start;
    vertical-align: top;
    border-top: 1px solid var(--hover-background);
  }
  .thing-keys th {
    font-weight: 400;
    color: var(--panel-muted);
  }
  .thing-keys td.key-origin {
    overflow-wrap: normal;
    white-space: nowrap;
    color: var(--panel-muted);
  }
</style>
