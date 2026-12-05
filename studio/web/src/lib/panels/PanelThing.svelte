<script lang="ts">
  // The content of the panel card for a thing (design 8 of the page redesign), in this order:
  // `Values`, the rows of the thing as the worker gives them (ValueRows.svelte); for a part,
  // `Mass on its frame`, each point mass on the frame of the part as a link to its row
  // (thing.ts `massOf`; no group when there is none); for the body and a point mass, `Totals of
  // the craft` (MassTotals.svelte; a point mass also says that it has no inertia of its own);
  // for a reference, `Read`, the notes of its read (or the error of the read), and `Groups`,
  // each CAD group with its switch; `Checks`, the rows of `checks` of the thing. Below the rows
  // of the thing, `Warnings`: each warning of the mesh on the thing, with the sign ⚠. The checks
  // and the warnings of a solve of an earlier picture are old (thing.ts). Each group can be made
  // small; the card keeps that by the kind of the thing.
  import Icon from "#lib/blocks/Icon.svelte";
  import Switch from "#lib/blocks/Switch.svelte";
  import type { SolveMessage, Thing } from "#lib/link/protocol.ts";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import CheckRows from "./CheckRows.svelte";
  import { POINT_MASS_NOTE, type LedgerTotal } from "./mass.ts";
  import MassTotals from "./MassTotals.svelte";
  import PanelGroup from "./PanelGroup.svelte";
  import { kindText } from "./shell.ts";
  import type { PanelState } from "./panel_state.svelte.ts";
  import {
    checksOf,
    displayName,
    referenceFacts,
    warningsOf,
    type Fact,
    type Link,
  } from "./thing.ts";
  import ValueRows from "./ValueRows.svelte";

  type Props = {
    /** The key of the thing in `craft.things`. */
    name: string;
    thing: Thing;
    /** The kind of the row of the thing: the key of the small groups. */
    kind: string;
    /** The checks of the solve, or null before they come. */
    solve: SolveMessage | null;
    /** The picture of the craft shown: a solve of an earlier picture is old. */
    picture: number;
    references: ReadonlyMap<string, ReferenceData>;
    layers: Layers;
    groupState: PanelState;
    /** The point masses on the frame of the thing (a part), as links to rows of the tree. */
    masses: Link[];
    /** For the body and a point mass, the totals of the craft (null with no scene) and true for
     *  a point mass; null for another thing. */
    totals: { total: LedgerTotal | null; point: boolean } | null;
    /** Select the row `id` of the tree (a link of the card). */
    onrow: (id: string) => void;
  };
  let {
    name,
    thing,
    kind,
    solve,
    picture,
    references,
    layers,
    groupState,
    masses,
    totals,
    onrow,
  }: Props = $props();

  const facts = $derived(factsOf(name));
  const checks = $derived(checksOf(solve, name, picture));
  const warnings = $derived(warningsOf(solve, name, picture));
  /** The reference of a reference thing, when its file was read. */
  const reference = $derived.by(() => {
    if (!name.startsWith("references.")) return null;
    const message = references.get(displayName(name))?.message;
    return message !== undefined && "groups" in message ? message : null;
  });

  /** The facts of a reference (the message of its read), else none. */
  function factsOf(key: string): Fact[] | string {
    if (!key.startsWith("references.")) return [];
    const data = references.get(displayName(key));
    return data ? referenceFacts(data.message) : "waiting for its file";
  }

  /** The small state of the group `id`, kept by the kind of the thing. */
  const isSmall = (id: string) => groupState.isSmall(kind, id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall(kind, id, small);
</script>

{#if thing.rows.length > 0}
  <PanelGroup
    id="values"
    title="Values"
    count={thing.rows.length}
    bind:small={() => isSmall("values"), (on) => setSmall("values", on)}
  >
    <ValueRows rows={thing.rows} />
  </PanelGroup>
{/if}

{#if warnings.length > 0}
  <PanelGroup
    id="warnings"
    title="Warnings"
    count={warnings.length}
    bind:small={() => isSmall("warnings"), (on) => setSmall("warnings", on)}
  >
    <ul class="warning-rows">
      {#each warnings as text, k (k)}
        <li class="warning-row" data-warning>
          <span class="warning-sign" aria-hidden="true">⚠</span>
          <span>{text}</span>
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

{#if typeof facts === "string" || facts.length > 0}
  <PanelGroup
    id="read"
    title="Read"
    bind:small={() => isSmall("read"), (on) => setSmall("read", on)}
  >
    {#if typeof facts === "string"}
      <p class="thing-wait">{facts}</p>
    {:else}
      <dl class="fact-rows">
        {#each facts as fact, k (k)}
          <div class="fact-row">
            <dt>{fact.name}</dt>
            <dd title={fact.text}>{fact.text}</dd>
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
  .warning-rows {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .warning-row {
    display: grid;
    grid-template-columns: 14px minmax(0, 1fr);
    column-gap: 8px;
    padding: 2px 2px;
    overflow-wrap: anywhere;
  }
  .warning-sign {
    color: var(--mark-busy);
    text-align: center;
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
