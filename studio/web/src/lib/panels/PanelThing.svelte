<script lang="ts">
  // The content of the panel card for a thing (design 8 of the page redesign), in this order:
  // for a copy of a piece, its note with the line of the piece as a link (it opens the text
  // there); the groups of its keys (thing.ts `groupsOf`); `Computed`, the facts of a part, a
  // frame or a reference; for a reference, `Groups`, each CAD group with its switch; `Checks`,
  // the rows of `checks` of the thing. Each group can be made small; the card keeps that by
  // the kind of the thing. With a place inside (a flap), the group of that place is full and
  // comes into view.
  import { untrack } from "svelte";
  import Switch from "#lib/blocks/Switch.svelte";
  import type {
    CraftMessage,
    SceneMessage,
    Thing,
  } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import { placeOf } from "#lib/text/places.ts";
  import CheckRows from "./CheckRows.svelte";
  import KeyRows from "./KeyRows.svelte";
  import PanelGroup from "./PanelGroup.svelte";
  import type { PanelState } from "./panel_state.svelte.ts";
  import {
    checksOf,
    displayName,
    frameFacts,
    groupsOf,
    newFacts,
    partFacts,
    referenceFacts,
    shortKey,
    type Fact,
  } from "./thing.ts";

  type Props = {
    /** The key of the thing in `craft.things`. */
    name: string;
    thing: Thing;
    /** The kind of the row of the thing: the key of the small groups. */
    kind: string;
    /** The place inside the thing (`flaps.port_half`), or null. */
    inside: string | null;
    /** A new number: a pick of the selection (the group of `inside` comes into view). */
    picks: number;
    craft: CraftMessage;
    scene: SceneMessage | null;
    references: ReadonlyMap<string, ReferenceData>;
    layers: Layers;
    groupState: PanelState;
    /** Open the text at the line of the thing. */
    ontext: () => void;
  };
  let {
    name,
    thing,
    kind,
    inside,
    picks,
    craft,
    scene,
    references,
    layers,
    groupState,
    ontext,
  }: Props = $props();

  const place = $derived(placeOf(name, craft.things, craft.places));
  const groups = $derived(groupsOf(thing));
  const facts = $derived(factsOf(name));
  const checks = $derived(checksOf(craft, name));
  /** The reference of a reference thing, when its file was read. */
  const reference = $derived.by(() => {
    if (!name.startsWith("references.")) return null;
    const message = references.get(displayName(name))?.message;
    return message !== undefined && "groups" in message ? message : null;
  });

  // the group of the place inside is full: a flap row shows the group of its flap, also at a
  // second pick of the same row (`picks`). A new craft message is not a pick: the effect reads
  // only `inside`, `kind` and `picks`.
  $effect(() => {
    const place = inside;
    const of = kind;
    void picks;
    if (place === null) return;
    untrack(() => {
      if (groups.some((group) => group.id === place))
        groupState.setSmall(of, place, false);
    });
  });

  function factsOf(key: string): Fact[] | string {
    const shown = displayName(key);
    if (key.startsWith("frames.")) {
      const frame = scene?.frames.find((f) => f.name === shown);
      return frame ? frameFacts(frame) : "the scene has no such frame";
    }
    if (key.startsWith("references.")) {
      const data = references.get(shown);
      return data ? referenceFacts(data.message) : "waiting for its file";
    }
    const part = scene?.parts.find((p) => p.name === key);
    return part ? partFacts(part) : [];
  }

  /** The facts that `Computed` shows: not those that a key row shows (ruling L5). */
  const computed = $derived(
    typeof facts === "string" ? facts : newFacts(facts, thing.keys),
  );

  /** The small state of the group `id`, kept by the kind of the thing. */
  const isSmall = (id: string) => groupState.isSmall(kind, id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall(kind, id, small);
</script>

{#if thing.copy !== null}
  <p class="copy-line">
    <span class="copy-note">{thing.note ?? `${thing.copy} copy`}</span>
    {#if place !== null}
      <button
        type="button"
        class="place-link"
        title="Show this line in the text"
        onclick={ontext}
      >
        {place.file}:{place.line}
      </button>
    {/if}
  </p>
{/if}

{#each groups as group (group.id)}
  <PanelGroup
    id={group.id}
    title={group.title}
    count={group.rows.length}
    bind:small={() => isSmall(group.id), (on) => setSmall(group.id, on)}
    chosen={group.id === inside}
    reveal={group.id === inside ? picks : null}
  >
    <KeyRows rows={group.rows} label={(key) => shortKey(group, key)} />
  </PanelGroup>
{/each}

{#if typeof computed === "string" || computed.length > 0}
  <PanelGroup
    id="computed"
    title="Computed"
    bind:small={() => isSmall("computed"), (on) => setSmall("computed", on)}
  >
    {#if typeof computed === "string"}
      <p class="thing-wait">{computed}</p>
    {:else}
      <dl class="fact-rows">
        {#each computed as fact, k (k)}
          <div class="fact-row">
            <dt>{fact.name}</dt>
            <dd title={fact.full}>{fact.text}</dd>
          </div>
        {/each}
      </dl>
    {/if}
  </PanelGroup>
{/if}

{#if reference !== null && reference.groups.length > 0}
  {@const file = displayName(name)}
  <PanelGroup
    id="cad-groups"
    title="Groups"
    count={reference.groups.length}
    bind:small={() => isSmall("cad-groups"), (on) => setSmall("cad-groups", on)}
  >
    <ul class="cad-rows">
      {#each reference.groups as group (group.name)}
        <li class="cad-row" data-cad-group={group.name}>
          <Switch
            label={group.name}
            checked={layers.groupVisible(file, group.name)}
            onchange={(on) => layers.setGroup(file, group.name, on)}
          />
          <span
            class="cad-count"
            title={group.layer.length > 0
              ? `layer ${group.layer.join(" / ")}`
              : undefined}
          >
            {group.count} triangles
          </span>
        </li>
      {/each}
    </ul>
  </PanelGroup>
{/if}

{#if checks.length > 0}
  <PanelGroup
    id="checks"
    title="Checks"
    count={checks.length}
    bind:small={() => isSmall("checks"), (on) => setSmall("checks", on)}
  >
    <CheckRows rows={checks} label={(check) => check.name} />
  </PanelGroup>
{/if}

<style>
  .copy-line {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    column-gap: 8px;
    margin: 0 0 6px;
    color: var(--panel-muted);
  }
  .copy-note {
    overflow-wrap: anywhere;
  }
  .place-link {
    font-family: var(--font-numbers);
    color: var(--accent);
    cursor: pointer;
  }
  .place-link:hover {
    text-decoration: underline;
  }
  .place-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
  .thing-wait {
    margin: 4px 0;
    color: var(--panel-muted);
  }
  .fact-rows {
    margin: 0;
  }
  /* the name at the left, the text at the right, or on the next line when it has no room */
  .fact-row {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    column-gap: 12px;
    min-height: var(--row-height);
    padding: 4px 2px;
    box-sizing: border-box;
  }
  .fact-row + .fact-row {
    border-top: 1px solid var(--hover-background);
  }
  dt {
    color: var(--panel-muted);
  }
  dd {
    flex: 1 1 auto;
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
    text-align: end;
    font-family: var(--font-numbers);
  }
  .cad-rows {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .cad-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 0 2px;
  }
  .cad-row + .cad-row {
    border-top: 1px solid var(--hover-background);
  }
  .cad-count {
    flex: none;
    color: var(--panel-muted);
    font-family: var(--font-numbers);
  }
</style>
