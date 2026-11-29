<script lang="ts">
  // A button with a text label, on SvButton of @svgrid/grid.
  import { SvButton } from "@svgrid/grid";

  type Props = {
    label: string;
    /** The accessible name when it must say more than the label; it starts with the label. */
    ariaLabel?: string;
    onclick: (event: MouseEvent) => void;
  };
  let { label, ariaLabel, onclick }: Props = $props();
</script>

<SvButton variant="secondary" {ariaLabel} {onclick}>{label}</SvButton>
