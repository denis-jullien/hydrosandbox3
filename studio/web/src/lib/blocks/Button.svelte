<script lang="ts">
  // A button with a text label, on the button of the kit (the outline look: a card ground and
  // a thin border). A quiet button has no border: a button of a bar that is a row of buttons.
  import { Button } from "#lib/kit/button/index.ts";

  type Props = {
    label: string;
    /** The accessible name when it must say more than the label; it starts with the label. */
    ariaLabel?: string;
    /** The words shown on hover (as `Hide the cards (F9)`). */
    title?: string;
    disabled?: boolean;
    /** True: no border (the bar around the button is the frame). */
    quiet?: boolean;
    onclick: (event: MouseEvent) => void;
  };
  let {
    label,
    ariaLabel,
    title,
    disabled = false,
    quiet = false,
    onclick,
  }: Props = $props();
</script>

<Button
  variant={quiet ? "ghost" : "outline"}
  aria-label={ariaLabel}
  {title}
  {disabled}
  onclick={(event: MouseEvent) => onclick(event)}
>
  {label}
</Button>
