<script lang="ts">
  // The content of the panel card for a thing (design 8 of the page redesign), in this order:
  // for a copy of a piece, its note with the line of the piece as a link (it opens the text
  // there); the groups of its keys (thing.ts `groupsOf`); for a servo, `Drives`, each frame
  // and each foil that it drives as a link to its row (thing.ts `drivesOf`; no group when it
  // drives nothing); for a part, `Mass on its frame`, each point mass on the frame of the part
  // as a link to its row (thing.ts `massOf`; no group when there is none); for the body and
  // a point mass, `Totals of the craft` (MassTotals.svelte; a point mass also says that it has
  // no inertia of its own); `Computed`, the facts of a part, a
  // frame or a reference; for a reference, `Groups`, each CAD group with its switch; `Checks`,
  // the rows of `checks` of the thing. Each group can be made small; the card keeps that by
  // the kind of the thing. With a place inside (a flap), the group of that place is full and
  // comes into view.
  //
  // In a piece tab (design 6.2 of the piece tabs; `inCraft` is not null) the thing is the thing
  // of the piece as its file writes it: the line of a worse copy (`The port copy: fault.`, with
  // the copy as a link), its keys, the group `In the craft` with the final name of each copy as
  // a link to the craft tab, and its checks (of the copy as written). `Computed` reads the
  // scene of the tab (view/tab_scene.ts): in a piece tab its names are the written names and a
  // place is in the axes of the piece.
  import { untrack } from "svelte";
  import Icon from "#lib/blocks/Icon.svelte";
  import Switch from "#lib/blocks/Switch.svelte";
  import type { CraftMessage, Thing } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import { placeOf } from "#lib/text/places.ts";
  import { frameOfThing, type TabScene } from "#lib/view/tab_scene.ts";
  import CheckRows from "./CheckRows.svelte";
  import KeyRows from "./KeyRows.svelte";
  import { POINT_MASS_NOTE, type LedgerTotal } from "./mass.ts";
  import MassTotals from "./MassTotals.svelte";
  import PanelGroup from "./PanelGroup.svelte";
  import { kindText } from "./shell.ts";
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
    type Link,
  } from "./thing.ts";
  import type { Copy, Worse } from "./tabs.ts";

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
    /** The scene of the tab (view/tab_scene.ts). */
    scene: TabScene | null;
    references: ReadonlyMap<string, ReferenceData>;
    layers: Layers;
    groupState: PanelState;
    /** What the thing drives (a servo), as links to rows of the tree. */
    drives: Link[];
    /** The point masses on the frame of the thing (a part), as links to rows of the tree. */
    masses: Link[];
    /** For the body and a point mass, the totals of the craft (null with no scene) and true for
     *  a point mass; null for another thing. */
    totals: { total: LedgerTotal | null; point: boolean } | null;
    /** Select the row `id` of the tree (a link of the card). */
    onrow: (id: string) => void;
    /** Open the text at the line of the thing. */
    ontext: () => void;
    /** In a piece tab: the copies of the thing in the craft (the group `In the craft`);
     *  null in the craft tab. */
    inCraft?: Copy[] | null;
    /** In a piece tab: the other copy when its mark is worse, or null. */
    worse?: Worse | null;
    /** Go to the craft tab and select the thing `thing` of the craft. */
    oncopy?: (thing: string) => void;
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
    drives,
    masses,
    totals,
    onrow,
    ontext,
    inCraft = null,
    worse = null,
    oncopy = () => {},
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
    if (thing.kind === "frame") {
      const frame = frameOfThing(scene, key);
      return frame && scene
        ? frameFacts(frame, scene)
        : "the scene has no such frame";
    }
    if (key.startsWith("references.")) {
      const data = references.get(shown);
      return data ? referenceFacts(data.message) : "waiting for its file";
    }
    const part = scene?.parts.find((p) => p.name === key);
    return part && scene ? partFacts(part, scene) : [];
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

{#if worse !== null}
  <p class="copy-line" data-worse>
    <span class="copy-note">{worse.words}</span>
    {#if worse.thing !== null}
      {@const copy = worse.thing}
      <button
        type="button"
        class="place-link"
        title="Select this copy in the craft tab"
        onclick={() => oncopy(copy)}
      >
        {displayName(copy)}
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

{#if inCraft !== null && inCraft.length > 0}
  <PanelGroup
    id="in-craft"
    title="In the craft"
    count={inCraft.length}
    bind:small={() => isSmall("in-craft"), (on) => setSmall("in-craft", on)}
  >
    <ul class="drive-rows">
      {#each inCraft as copy (copy.thing)}
        <li>
          <button
            type="button"
            class="drive-row"
            title={`Select ${copy.name} in the craft tab`}
            onclick={() => oncopy(copy.thing)}
          >
            <span class="drive-name">{copy.name}</span>
          </button>
        </li>
      {/each}
    </ul>
  </PanelGroup>
{/if}

{#if drives.length > 0}
  <PanelGroup
    id="drives"
    title="Drives"
    count={drives.length}
    bind:small={() => isSmall("drives"), (on) => setSmall("drives", on)}
  >
    <ul class="drive-rows">
      {#each drives as link (link.id)}
        <li>
          <button
            type="button"
            class="drive-row"
            data-drives={link.name}
            title={`Select ${link.name}`}
            onclick={() => onrow(link.id)}
          >
            <span class="drive-icon"><Icon name={link.kind} /></span>
            <span class="drive-name">{link.name}</span>
            <span class="drive-kind">{kindText(link.kind)}</span>
          </button>
        </li>
      {/each}
    </ul>
  </PanelGroup>
{/if}

{#if masses.length > 0}
  <PanelGroup
    id="mass-on"
    title="Mass on its frame"
    count={masses.length}
    bind:small={() => isSmall("mass-on"), (on) => setSmall("mass-on", on)}
  >
    <ul class="drive-rows">
      {#each masses as link (link.id)}
        <li>
          <button
            type="button"
            class="drive-row"
            data-mass={link.name}
            title={`Select ${link.name}`}
            onclick={() => onrow(link.id)}
          >
            <span class="drive-icon"><Icon name={link.kind} /></span>
            <span class="drive-name">{link.name}</span>
            <span class="drive-kind">{kindText(link.kind)}</span>
          </button>
        </li>
      {/each}
    </ul>
  </PanelGroup>
{/if}

{#if totals !== null}
  <PanelGroup
    id="totals"
    title="Totals of the craft"
    bind:small={() => isSmall("totals"), (on) => setSmall("totals", on)}
  >
    {#if totals.point}
      <p class="mass-note">{POINT_MASS_NOTE}</p>
    {/if}
    <MassTotals total={totals.total} />
  </PanelGroup>
{/if}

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
  .mass-note {
    margin: 4px 0;
    color: var(--panel-muted);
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
  .drive-rows {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .drive-rows > li + li {
    border-top: 1px solid var(--hover-background);
  }
  .drive-row {
    display: flex;
    align-items: center;
    gap: 8px;
    box-sizing: border-box;
    width: 100%;
    min-height: var(--row-height);
    padding: 0 2px;
    border-radius: var(--control-radius);
    text-align: start;
    cursor: pointer;
  }
  .drive-row:hover {
    background: var(--hover-background);
  }
  .drive-row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .drive-icon {
    display: inline-flex;
    color: var(--panel-muted);
  }
  .drive-name {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--accent);
  }
  .drive-kind {
    flex: none;
    color: var(--panel-muted);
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
