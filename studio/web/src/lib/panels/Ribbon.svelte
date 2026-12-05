<script lang="ts">
  // The ribbon (design 9 of the page redesign): one row under the header, a solid bar. At its
  // left, the kind of the selected thing (no word when nothing is selected: the header has the
  // name of the craft); then the tools of the selection (ribbon.ts) in their groups, each group
  // with its name at its left in quiet capitals and a thin rule before it, as the tool bar of
  // SimScale; at its right, the switch of the code card. The word at the left has the width of
  // the tree column (`--tree-width`: the shell sets it to the width of the tree card now): the
  // tools start above the panel card and do not move when the word changes.
  import Tool from "#lib/blocks/Tool.svelte";
  import { codeSwitchTitle, type ToolSpec } from "./ribbon.ts";

  type Props = {
    /** The word at the left, or null. */
    kind: string | null;
    tools: ToolSpec[];
    /** Run the tool `tool` (a click, or Enter on it). */
    onrun: (tool: ToolSpec) => void;
    /** True when the code card is open. */
    codeOpen: boolean;
    /** True when the open code card is small (its title only). */
    codeSmall: boolean;
    /** Open the code card at the line of the selected thing, or close it. */
    oncode: () => void;
  };
  let { kind, tools, onrun, codeOpen, codeSmall, oncode }: Props = $props();

  /** The name of each group of tools on the screen (ToolSpec.group is the name in the code). */
  const GROUP_WORDS: Readonly<Record<string, string>> = {
    Thing: "Selection",
    Display: "Display",
  };

  /** The tools in runs of one group, in their order. */
  const groups = $derived(
    tools.reduce<{ name: string; tools: ToolSpec[] }[]>((runs, tool) => {
      const last = runs.at(-1);
      if (last?.name === tool.group) last.tools.push(tool);
      else runs.push({ name: tool.group, tools: [tool] });
      return runs;
    }, []),
  );
</script>

<div
  class="ribbon-bar"
  data-area="ribbon"
  data-covers
  role="group"
  aria-label="Tools of the selection"
>
  <span class="ribbon-kind" title={kind ?? undefined}>{kind ?? ""}</span>
  {#each groups as group (group.name)}
    {@const words = GROUP_WORDS[group.name] ?? group.name}
    <div class="ribbon-group" role="group" aria-label={words}>
      <span class="ribbon-group-name" aria-hidden="true">{words}</span>
      {#each group.tools as tool (tool.id)}
        <Tool
          label={tool.label}
          icon={tool.icon}
          pressed={tool.pressed}
          title={tool.title}
          onclick={() => onrun(tool)}
        />
      {/each}
    </div>
  {/each}
  <span class="ribbon-room"></span>
  <div class="ribbon-end">
    <Tool
      label="Code"
      icon="text"
      pressed={codeOpen}
      title={codeSwitchTitle(codeOpen, codeSmall)}
      onclick={oncode}
    />
  </div>
</div>

<style>
  .ribbon-bar {
    display: flex;
    align-items: center;
    box-sizing: border-box;
    height: var(--ribbon-height);
    padding: 0 var(--gap) 0 16px;
    background: var(--panel-background);
    color: var(--panel-text);
    border-bottom: 1px solid var(--panel-border);
    font-size: var(--font-size);
    line-height: var(--line-height);
    pointer-events: auto;
  }
  /* as a section of the tree: capitals, a little heavier */
  .ribbon-kind {
    flex: none;
    box-sizing: border-box;
    width: calc(var(--gap) + var(--tree-width) - 16px);
    padding-right: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  /* a group of tools: a thin rule before it, its name at its left (quiet: the muted colour,
     4.5:1 or more, and no weight) */
  .ribbon-group,
  .ribbon-end {
    display: flex;
    align-items: center;
    gap: 2px;
    align-self: stretch;
    margin: 8px 0;
    padding: 0 10px 0 12px;
    border-left: 1px solid var(--panel-border);
  }
  .ribbon-group-name {
    margin-right: 6px;
    color: var(--panel-muted);
    letter-spacing: 0.06em;
    text-transform: uppercase;
    white-space: nowrap;
  }
  .ribbon-end {
    padding: 0 0 0 6px;
  }
  .ribbon-room {
    flex: 1 1 0;
  }
</style>
