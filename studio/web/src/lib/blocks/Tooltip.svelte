<script lang="ts">
  // A hover text with content of its own (a key, a value with its formula), on the tooltip of
  // the kit. It shows when the pointer or the keyboard focus is on its control; Escape hides
  // it. The snippet `trigger` gets the properties of the control: put them on one element that
  // can take the focus, as `<button {...props}>`.
  import type { Snippet } from "svelte";
  import * as Tooltip from "#lib/kit/tooltip/index.ts";

  type Props = {
    open?: boolean;
    trigger: Snippet<[Record<string, unknown>]>;
    children: Snippet;
  };
  let { open = $bindable(false), trigger, children }: Props = $props();
</script>

<Tooltip.Provider delayDuration={300}>
  <Tooltip.Root bind:open>
    <Tooltip.Trigger>
      {#snippet child({ props })}
        {@render trigger(props)}
      {/snippet}
    </Tooltip.Trigger>
    <Tooltip.Content side="bottom" sideOffset={6}>
      {@render children()}
    </Tooltip.Content>
  </Tooltip.Root>
</Tooltip.Provider>
