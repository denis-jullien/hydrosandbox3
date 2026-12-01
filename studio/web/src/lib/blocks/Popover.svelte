<script lang="ts">
  // A small card that opens from a button, on the popover of the kit. The snippet `trigger`
  // is the content of the button (a label, or an icon with a label). Escape, a click outside
  // and a second click on the button close it; the focus goes back to the button. The card
  // stays 8 px inside the window. `label`: the name of the button for a screen reader, when
  // its content is an icon only.
  import type { Snippet } from "svelte";
  import { buttonVariants } from "#lib/kit/button/index.ts";
  import * as Popover from "#lib/kit/popover/index.ts";

  type Props = {
    open?: boolean;
    label?: string;
    trigger: Snippet;
    children: Snippet;
  };
  let { open = $bindable(false), label, trigger, children }: Props = $props();
</script>

<Popover.Root bind:open>
  <Popover.Trigger
    class={buttonVariants({ variant: "outline" })}
    aria-label={label}
    title={label}
  >
    {@render trigger()}
  </Popover.Trigger>
  <Popover.Content
    align="start"
    collisionPadding={8}
    class="w-auto min-w-56 gap-0"
  >
    {@render children()}
  </Popover.Content>
</Popover.Root>
