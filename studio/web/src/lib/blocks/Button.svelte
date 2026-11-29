<script lang="ts">
  // A button with a text label, on the button of the kit (the outline look: a card ground and
  // a thin border).
  import { Button } from "#lib/kit/button/index.ts";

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

<Button
  variant="outline"
  aria-label={ariaLabel}
  {title}
  {disabled}
  onclick={(event: MouseEvent) => onclick(event)}
>
  {label}
</Button>
