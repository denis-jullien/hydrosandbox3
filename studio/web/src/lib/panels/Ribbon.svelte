<script lang="ts">
  // The ribbon (design 9 of the page redesign): one row under the header, a solid bar. At its
  // left, the kind of the selected thing (the name of the craft when nothing is selected);
  // then the tools of that kind, which the page gives as a snippet of `Tool` blocks; at its
  // right, the switch of the text card. The word at the left has the width of the tree
  // column (`--tree-width`: the shell sets it to the width of the tree card now): the tools
  // start above the panel card and do not move when the word changes.
  import type { Snippet } from "svelte";
  import Tool from "#lib/blocks/Tool.svelte";
  import { keyOf } from "#lib/keys.ts";

  type Props = {
    /** The word at the left. */
    kind: string | null;
    /** True when the text card is open. */
    textOpen: boolean;
    /** Open the text card at the line of the selected thing, or close it. */
    ontext: () => void;
    tools?: Snippet;
  };
  let { kind, textOpen, ontext, tools }: Props = $props();

  const key = keyOf("toggle_text");
</script>

<div
  class="ribbon-bar"
  data-area="ribbon"
  data-covers
  role="group"
  aria-label="Tools of the selection"
>
  <span class="ribbon-kind" title={kind ?? undefined}>{kind ?? ""}</span>
  <div class="ribbon-tools">{@render tools?.()}</div>
  <span class="ribbon-room"></span>
  <div class="ribbon-end">
    <Tool
      label="Text"
      icon="text_card"
      pressed={textOpen}
      title={key ? `Text card (${key})` : "Text card"}
      onclick={ontext}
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
  .ribbon-tools,
  .ribbon-end {
    display: flex;
    align-items: center;
    gap: 2px;
    align-self: stretch;
    margin: 8px 0;
    padding: 0 6px;
    border-left: 1px solid var(--panel-border);
  }
  /* a kind with no tool: no rule after the word */
  .ribbon-tools:not(:has(button)) {
    display: none;
  }
  .ribbon-end {
    padding-right: 0;
  }
  .ribbon-room {
    flex: 1 1 0;
  }
</style>
