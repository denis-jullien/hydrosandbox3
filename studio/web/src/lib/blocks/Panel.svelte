<script lang="ts">
  // A floating panel on SvCollapsible of @svgrid/grid: a title, and a click on it makes the
  // panel small (its title only) or full again.
  import { SvCollapsible } from "@svgrid/grid";
  import type { Snippet } from "svelte";

  type Props = {
    title: string;
    small?: boolean;
    width?: number;
    children?: Snippet;
  };
  let { title, small = false, width, children }: Props = $props();

  let open = $derived(!small); // a click on the title changes it; a new `small` resets it
</script>

<section
  class="panel"
  style:width={width === undefined ? undefined : `${width}px`}
>
  <SvCollapsible {title} bind:open>
    {@render children?.()}
  </SvCollapsible>
</section>

<style>
  .panel {
    box-sizing: border-box;
    background: var(--panel-background);
    border-radius: 10px;
    box-shadow: var(--panel-shadow);
    font-size: var(--font-size);
  }
</style>
