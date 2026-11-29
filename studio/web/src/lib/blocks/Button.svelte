<script lang="ts">
  // A button with a text label, on SvButton of @svgrid/grid.
  import { SvButton } from "@svgrid/grid";

  type Props = { label: string; onclick: (event: MouseEvent) => void };
  let { label, onclick }: Props = $props();
</script>

<SvButton variant="secondary" {onclick}>{label}</SvButton>
