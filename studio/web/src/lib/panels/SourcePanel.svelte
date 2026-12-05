<script lang="ts">
  // The groups of the panel card of a source file (design 8), below its values (the kind, the
  // placement, the SHA-256, the parts: the rows of the worker). From the `source` message of the
  // file: its note; for a `.foil` file, `Elements` (each element of the file with the part that
  // uses it, or `not used by a part`), `Curves` (SourceCurves.svelte) and `Sections` (the name
  // and the outline of each); for a reference, `Groups` (the groups of each reference of the
  // file, from its read). Only a `source` of the craft shown is drawn (`sourceStateOf`): else
  // one line says that the curves are made again (and that they wait for the job sources while
  // it waits or runs), or that the job was stopped or failed for this file.
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import PanelGroup from "./PanelGroup.svelte";
  import type { PanelState } from "./panel_state.svelte.ts";
  import {
    elementWords,
    sectionPath,
    sectionPoints,
    sourceWords,
    type SourceState,
  } from "./source.ts";
  import SourceCurves from "./SourceCurves.svelte";

  type Props = {
    /** The state of the `source` of the file (`sourceStateOf`). */
    state: SourceState;
    references: ReadonlyMap<string, ReferenceData>;
    /** The kind of the row of the file: the key of the small groups. */
    kind: string;
    groupState: PanelState;
  };
  let { state, references, kind, groupState }: Props = $props();

  const isSmall = (id: string) => groupState.isSmall(kind, id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall(kind, id, small);
  const source = $derived(state.state === "made" ? state.source : null);
  const message = $derived(source?.message ?? null);
  const used = $derived(
    message?.elements.filter((each) => each.part !== null) ?? [],
  );
  /** The size of the drawing of a section, in its own units. */
  const SECTION = { w: 120, h: 30 };
</script>

{#if source === null || message === null}
  <p class="source-wait" data-source-wait={state.state}>
    {sourceWords(state)}
  </p>
{:else}
  {#if message.note !== null}
    <p class="source-note" data-source-note>{message.note}</p>
  {/if}
  {#if message.kind === "foil_file"}
    <PanelGroup
      id="elements"
      title="Elements"
      count={message.elements.length}
      bind:small={() => isSmall("elements"), (on) => setSmall("elements", on)}
    >
      <dl class="element-rows">
        {#each message.elements as element, k (k)}
          <div class="element-row" data-element={element.name}>
            <dt>{element.name}</dt>
            <dd class:unused={element.part === null}>
              {elementWords(element)}
            </dd>
          </div>
        {/each}
      </dl>
    </PanelGroup>
    {#if used.length > 0}
      <PanelGroup
        id="curves"
        title="Curves along the span"
        count={4}
        bind:small={() => isSmall("curves"), (on) => setSmall("curves", on)}
      >
        <SourceCurves {source} />
      </PanelGroup>
    {/if}
    <PanelGroup
      id="sections"
      title="Sections"
      count={message.sections.length}
      bind:small={() => isSmall("sections"), (on) => setSmall("sections", on)}
    >
      <ul class="section-rows">
        {#each message.sections as section, k (section.name)}
          <li class="section-row" data-section={section.name}>
            <span class="section-name" title={section.name}>
              {k}: {section.name}
            </span>
            <svg
              class="section-box"
              viewBox={`-2 -2 ${SECTION.w + 4} ${SECTION.h + 4}`}
              role="img"
              aria-label={`the section ${section.name}`}
            >
              <path
                class="section-line"
                d={sectionPath(
                  sectionPoints(source, section),
                  section.upper,
                  SECTION,
                )}
              />
            </svg>
          </li>
        {/each}
      </ul>
    </PanelGroup>
  {:else if message.kind === "reference"}
    {@const groups = message.references.flatMap((name) => {
      const read = references.get(name)?.message;
      return read !== undefined && "groups" in read
        ? read.groups.map((group) => ({ name, group }))
        : [];
    })}
    <PanelGroup
      id="file-groups"
      title="Groups"
      count={groups.length}
      bind:small={
        () => isSmall("file-groups"), (on) => setSmall("file-groups", on)
      }
    >
      {#if groups.length === 0}
        <p class="source-wait">no group: the file was not read</p>
      {:else}
        <dl class="element-rows">
          {#each groups as { name, group } (`${name}/${group.name}`)}
            <div class="element-row" data-file-group={group.name}>
              <dt>{group.name}</dt>
              <dd>{group.count} triangles</dd>
            </div>
          {/each}
        </dl>
      {/if}
    </PanelGroup>
  {/if}
{/if}

<style>
  .source-wait,
  .source-note {
    margin: 4px 0 8px;
    color: var(--panel-muted);
  }
  .element-rows {
    margin: 0;
  }
  .element-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 8px;
    min-height: var(--row-height);
    align-items: center;
  }
  .element-row dt,
  .element-row dd {
    margin: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .element-row dd.unused {
    color: var(--panel-muted);
  }
  .section-rows {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .section-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 120px;
    gap: 8px;
    align-items: center;
    min-height: 34px;
  }
  .section-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .section-box {
    display: block;
    width: 120px;
    height: 34px;
  }
  .section-line {
    fill: none;
    stroke: var(--panel-text);
    stroke-width: 1.25;
    vector-effect: non-scaling-stroke;
  }
</style>
