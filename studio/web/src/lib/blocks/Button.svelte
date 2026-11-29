<script lang="ts">
  // A button with a text label, on SvButton of @svgrid/grid. SvButton has no title: a `title`
  // (the key of the action, shown on hover) is on a box around it with no box of its own.
  import { SvButton } from "@svgrid/grid";

  type Props = {
    label: string;
    /** The accessible name when it must say more than the label; it starts with the label. */
    ariaLabel?: string;
    /** The words shown on hover (as `Show text (F8)`). */
    title?: string;
    disabled?: boolean;
    onclick: (event: MouseEvent) => void;
  };
  let { label, ariaLabel, title, disabled = false, onclick }: Props = $props();
</script>

{#if title}
  <span class="titled" {title}>
    <SvButton variant="secondary" {ariaLabel} {disabled} {onclick}>
      {label}
    </SvButton>
  </span>
{:else}
  <SvButton variant="secondary" {ariaLabel} {disabled} {onclick}>
    {label}
  </SvButton>
{/if}

<style>
  .titled {
    display: contents;
  }
</style>
