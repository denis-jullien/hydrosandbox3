<script lang="ts">
  // An on/off switch with its words beside it, on the switch of the kit. The words say the
  // state too (`on`, `off`): the position and the colour are not the only signal. A switch
  // that cannot act now is disabled with the reason beside it.
  import { Switch } from "#lib/kit/switch/index.ts";

  type Props = {
    label: string;
    checked: boolean;
    disabled?: boolean;
    /** Words beside a disabled switch: why it does not act. */
    reason?: string;
    onchange: (checked: boolean) => void;
  };
  let { label, checked, disabled = false, reason, onchange }: Props = $props();
  const id = $props.id();
</script>

<div class="switch" class:disabled>
  <!-- the page owns the state: the switch shows `checked` and asks for a change -->
  <Switch {id} {disabled} bind:checked={() => checked, (on) => onchange(on)} />
  <label for={id}>{label}</label>
  <span class="state" aria-hidden="true">{checked ? "on" : "off"}</span>
  {#if reason}<span class="reason">{reason}</span>{/if}
</div>

<style>
  .switch {
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: var(--row-height);
  }
  label {
    cursor: pointer;
  }
  .disabled label {
    cursor: default;
  }
  .state,
  .reason {
    color: var(--panel-muted);
    font-size: var(--font-size-small);
  }
</style>
