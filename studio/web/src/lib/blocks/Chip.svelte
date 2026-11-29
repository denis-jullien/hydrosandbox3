<script lang="ts">
  // A small word in a frame: the origin of a number (`typed`, `formula`), a count, a state.
  // The word is the signal; the tone adds a colour to it.
  type Props = {
    text: string;
    tone?: "plain" | "accent" | "fault" | "good";
  };
  let { text, tone = "plain" }: Props = $props();
</script>

<span class="chip" data-tone={tone}>{text}</span>

<style>
  .chip {
    display: inline-flex;
    align-items: center;
    height: 20px;
    padding: 0 7px;
    border: 1px solid var(--panel-border);
    border-radius: 10px;
    background: var(--panel-background);
    color: var(--panel-muted);
    font-size: var(--font-size-small);
    line-height: 18px;
    white-space: nowrap;
  }
  .chip[data-tone="accent"] {
    border-color: var(--accent);
    background: var(--chosen-background);
    color: var(--accent);
  }
  .chip[data-tone="fault"] {
    border-color: var(--fault-text);
    color: var(--fault-text);
  }
  .chip[data-tone="good"] {
    border-color: var(--mark-checked);
    color: var(--mark-checked);
  }
</style>
