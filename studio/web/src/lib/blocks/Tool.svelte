<script lang="ts">
  // A tool of the ribbon (design 9 of the page redesign): its icon above its label. A tool is
  // an action (`pressed` is null) or a switch (`pressed` is true or false). A switch that is
  // on has the chosen ground and a bar at its foot: the colour is not the only signal.
  import Icon from "./Icon.svelte";

  type Props = {
    label: string;
    /** A name of Icon.svelte. */
    icon: string;
    /** Null: an action. True or false: a switch, on or off. */
    pressed?: boolean | null;
    /** The words shown on hover (as `Fit: show all of rudder_port`). */
    title?: string | null;
    onclick: () => void;
  };
  let { label, icon, pressed = null, title = null, onclick }: Props = $props();
</script>

<button
  type="button"
  class="tool"
  aria-pressed={pressed ?? undefined}
  title={title ?? undefined}
  onclick={() => onclick()}
>
  <Icon name={icon} />
  <span class="label">{label}</span>
</button>

<style>
  .tool {
    --icon-size: 18px;
    display: inline-flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 2px;
    box-sizing: border-box;
    height: 48px;
    min-width: 48px;
    padding: 4px 8px;
    border-radius: var(--control-radius);
    color: var(--panel-muted);
    font-size: var(--font-size);
    line-height: var(--line-height);
    white-space: nowrap;
    cursor: pointer;
    user-select: none;
  }
  .label {
    color: var(--panel-text);
  }
  .tool:hover {
    background: var(--hover-background);
    color: var(--panel-text);
  }
  .tool:active {
    background: var(--chosen-background);
  }
  .tool[aria-pressed="true"] {
    background: var(--chosen-background);
    color: var(--accent);
    box-shadow: inset 0 -2px 0 var(--accent);
  }
  .tool[aria-pressed="true"] .label {
    color: var(--accent);
    font-weight: 500;
  }
  .tool:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
</style>
