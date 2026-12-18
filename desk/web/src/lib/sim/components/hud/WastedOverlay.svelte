<!--
  The map anchor's jump, GTA V style (hud/wasted.ts): the screen greys (darkening briefly around the
  jump, which hides the terrain swap), a dark band holds a red "wasted", then it all fades back. CSS over
  the canvas; visual only.
-->
<script lang="ts">
    import { wastedFrame, wastedStart } from './wasted';

    // The animation clock (rAF time, performance.now()'s), ticking while a sequence shows.
    let now = $state(0);
    $effect(() => {
        if ($wastedStart === null) return;
        let id = requestAnimationFrame(function tick(t) {
            now = t;
            id = requestAnimationFrame(tick);
        });
        return () => cancelAnimationFrame(id);
    });
    const f = $derived($wastedStart === null ? { grey: 0, text: 0, dim: 0 } : wastedFrame((now - $wastedStart) / 1000));
    const grey = $derived(f.grey);
    const text = $derived(f.text);
    const brightness = $derived((1 - 0.3 * f.grey) * (1 - 0.85 * f.dim));
</script>

{#if grey > 0 || text > 0}
    <div class="absolute inset-0 z-30 pointer-events-none" style:backdrop-filter="grayscale({grey}) brightness({brightness})">
        <div class="absolute inset-x-0 top-1/2 -translate-y-1/2 flex justify-center py-5" style:background="rgba(0, 0, 0, {0.55 * text})">
            <span class="wasted" style:opacity={text}>wasted</span>
        </div>
    </div>
{/if}

<style>
    .wasted {
        font-family: Georgia, 'Times New Roman', serif;
        font-weight: 900;
        font-size: clamp(3rem, 9vw, 7rem);
        line-height: 1;
        color: #d0161b;
        -webkit-text-stroke: 2px #1a0000;
        text-shadow: 0 3px 10px rgba(0, 0, 0, 0.6);
    }
</style>
