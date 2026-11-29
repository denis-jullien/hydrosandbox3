<script lang="ts">
  // A button with a text label, on SvButton of @svgrid/grid.
  import { SvButton } from "@svgrid/grid";

  type Props = {
    label: string;
    /** The accessible name when it must say more than the label; it starts with the label. */
    ariaLabel?: string;
    disabled?: boolean;
    onclick: (event: MouseEvent) => void;
  };
  let { label, ariaLabel, disabled = false, onclick }: Props = $props();
</script>

<SvButton variant="secondary" {ariaLabel} {disabled} {onclick}>
  {label}
</SvButton>
