<script lang="ts">
  // The mark of the state of a thing (design 7.2 of the page redesign). Each mark has a shape
  // of its own, so the colour is not the only signal: a tick (checked), a disc with the sign
  // `!` (fault), a ring with a gap that turns (busy), a hollow ring (not checked). The word
  // is its name for a screen reader and its hover text (marks.ts gives the word of a mark
  // when the caller gives none). No mark draws nothing.
  import type { Mark } from "#lib/link/protocol.ts";
  import { markWord } from "./marks.ts";

  type Props = {
    mark: Mark | null;
    /** The word of the mark (`checked`, the message of a fault); null: the word of the mark
     *  (marks.ts). */
    word?: string | null;
  };
  let { mark, word = null }: Props = $props();
</script>

{#if mark !== null}
  <span
    class="mark"
    data-mark={mark}
    role="img"
    aria-label={word ?? markWord(mark)}
    title={word ?? markWord(mark)}
  >
    <svg viewBox="0 0 14 14" aria-hidden="true">
      {#if mark === "checked"}
        <path class="line" d="M2.6 7.5 5.6 10.4 11.4 3.9" />
      {:else if mark === "fault"}
        <circle class="disc" cx="7" cy="7" r="6.5" />
        <path class="sign" d="M7 3.5v4.2" />
        <circle class="dot" cx="7" cy="10.3" r="1.05" />
      {:else if mark === "busy"}
        <circle class="track" cx="7" cy="7" r="5" />
        <path class="line turn" d="M7 2a5 5 0 1 1-5 5" />
      {:else}
        <circle class="hollow" cx="7" cy="7" r="4.75" />
      {/if}
    </svg>
  </span>
{/if}

<style>
  .mark {
    display: inline-flex;
    flex: none;
    width: 14px;
    height: 14px;
  }
  .mark[data-mark="checked"] {
    color: var(--mark-checked);
  }
  .mark[data-mark="fault"] {
    color: var(--mark-fault);
  }
  .mark[data-mark="busy"] {
    color: var(--mark-busy);
  }
  .mark[data-mark="unchecked"] {
    color: var(--mark-unchecked);
  }
  svg {
    width: 100%;
    height: 100%;
    fill: none;
    stroke: currentColor;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .line {
    stroke-width: 2;
  }
  .disc {
    fill: currentColor;
    stroke: none;
  }
  /* the sign `!` in the colour of the card: 6.5:1 on the disc */
  .sign {
    stroke: var(--panel-background);
    stroke-width: 1.9;
  }
  .dot {
    fill: var(--panel-background);
    stroke: none;
  }
  .track {
    stroke-width: 2;
    opacity: 0.28;
  }
  .hollow {
    stroke-width: 1.5;
  }
  .turn {
    transform-origin: 7px 7px;
    animation: turn 1.1s linear infinite;
  }
  @keyframes turn {
    to {
      transform: rotate(360deg);
    }
  }
  /* the gap of the ring still says "busy" when it does not turn */
  @media (prefers-reduced-motion: reduce) {
    .turn {
      animation: none;
    }
  }
</style>
