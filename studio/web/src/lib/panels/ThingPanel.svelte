<script lang="ts">
  // The panel of the selected thing, beside the tree (design 9.2): its name and the word
  // `selected`, the note of a copy of a mirrored piece, its place `file:line`, its facts (a
  // part, a frame, a reference), its keys with their values (a default has the word
  // `default`), and its actions as buttons.
  import Button from "#lib/blocks/Button.svelte";
  import Card from "#lib/blocks/Card.svelte";
  import { keyOf } from "#lib/keys.ts";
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
    /** The key of the thing in `craft.things`. */
    name: string;
    things: Readonly<Record<string, Thing>>;
    places: readonly Place[];
    scene: SceneMessage | null;
    references: ReadonlyMap<string, ReferenceData>;
    /** True when this thing is isolated now. */
    isolated: boolean;
    /** True when the thing has something drawn to fit to. */
    canFit: boolean;
    onisolate: () => void;
    onshowall: () => void;
    onfit: () => void;
    /** Open the text panel at the line of the key of the thing. */
    onshowtext: () => void;
    small?: boolean;
    width?: number;
    /** The largest height of the card (a CSS length); its body scrolls. */
    maxHeight?: string;
  };
  let {
    name,
    things,
    places,
    scene,
    references,
    isolated,
    canFit,
    onisolate,
    onshowall,
    onfit,
    onshowtext,
    small = $bindable(false),
    width = $bindable(340),
    maxHeight,
  }: Props = $props();

  const thing = $derived(things[name]);
  const shownName = $derived(displayName(name));
  const place = $derived(placeOf(name, things, places));
  const key = keyOf("show_text");
  const facts = $derived(factsOf());
  const keys = $derived(keyRows(thing.keys));

  function factsOf(): Fact[] | string {
    if (name.startsWith("frames.")) {
      const frame = scene?.frames.find((f) => f.name === shownName);
      return frame ? frameFacts(frame) : "the scene has no such frame";
    }
    if (name.startsWith("references.")) {
      const data = references.get(shownName);
      return data ? referenceFacts(data.message) : "◷ waiting for its file";
    }
    const part = scene?.parts.find((p) => p.name === name);
    return part ? partFacts(part) : [];
  }
</script>

<div class="panel" data-panel="thing" style:max-height={maxHeight}>
  <Card
    title={shownName}
    kind={thing.kind}
    bind:small
    bind:width
    minWidth={240}
    maxWidth={600}
  >
    <p class="selected">
      <span class="sign" aria-hidden="true">●</span>
      selected: <strong>{shownName}</strong>, {thing.kind}
    </p>
    {#if thing.note}<p class="note">{thing.note}</p>{/if}
    <p class="place">
      {place ? `${place.file}:${place.line}` : `${thing.file} (no line)`}
    </p>

    {#if typeof facts === "string"}
      <p class="muted">{facts}</p>
    {:else if facts.length > 0}
      <dl class="facts">
        {#each facts as fact, k (k)}
          <dt>{fact.name}</dt>
          <dd title={fact.full}>{fact.text}</dd>
        {/each}
      </dl>
    {/if}

    {#if keys.length > 0}
      <table class="keys">
        <caption>keys</caption>
        <tbody>
          {#each keys as row (row.key)}
            <tr>
              <th scope="row">{row.key}</th>
              <td>{row.text}</td>
              <td class="mark">{row.mark ?? ""}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    {/if}

    <div class="actions">
      <Button
        label="Show text"
        ariaLabel={`Show text: the line of ${shownName} in its file`}
        title={key ? `Show text (${key})` : "Show text"}
        onclick={onshowtext}
      />
      {#if isolated}
        <Button
          label="Show all"
          ariaLabel="Show all: end the isolation"
          onclick={onshowall}
        />
      {:else}
        <Button
          label="Isolate"
          ariaLabel={`Isolate: hide the parts other than ${shownName}`}
          onclick={onisolate}
        />
      {/if}
      <Button
        label="Fit"
        ariaLabel={`Fit: show all of ${shownName}`}
        disabled={!canFit}
        onclick={onfit}
      />
    </div>
  </Card>
</div>

<style>
  /* the card is not higher than this box: its body scrolls */
  .panel {
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  p {
    margin: 4px 0;
  }
  .selected .sign {
    color: var(--accent);
  }
  .note,
  .place {
    color: var(--panel-muted);
  }
  .muted {
    color: var(--panel-muted);
    font-size: var(--font-size-small);
  }
  .facts {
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
  .keys {
    width: 100%;
    border-collapse: collapse;
    margin: 8px 0;
  }
  caption {
    text-align: start;
    font-weight: 600;
    padding-bottom: 2px;
  }
  .keys th,
  .keys td {
    overflow-wrap: anywhere; /* a long value wraps; it is not cut */
    padding: 2px 6px 2px 0;
    text-align: start;
    vertical-align: top;
    border-top: 1px solid var(--hover-background);
  }
  .keys th {
    font-weight: 400;
    color: var(--panel-muted);
  }
  .keys td.mark {
    overflow-wrap: normal;
    white-space: nowrap;
  }
  .mark {
    color: var(--panel-muted);
    font-size: var(--font-size-small);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 8px;
  }
</style>
