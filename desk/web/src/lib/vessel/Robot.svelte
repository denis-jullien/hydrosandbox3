<!--
  Robot — the vessel of `/fcs/scene` (`vesselScene`), inside the vessel group: its root turns body
  FSD into the vessel frame. Each frame of the craft (link) takes its pose from the `/tf` frames
  `hs/<name>` (tfTracker) at the render clock of the body pose (poseTracker.currentSimT), every
  frame. Foil and flap meshes are painted by strip with the load of key G
  (overlay.ts) through the shared texture. With that off the air of `/fcs/plant/ventilation`
  (ventilation.ts) paints the strips.
-->
<script lang="ts">
    import { T, useTask } from '@threlte/core';
    import { FLAP_COLOUR, FOIL_COLOUR, vesselScene } from '$lib/vessel/scene';
    import { poseLinks, tfTracker } from '$lib/vessel/tfTracker';
    import LinkOverlays from '$lib/vessel/LinkOverlays.svelte';
    import VortexLayer from '$lib/vessel/VortexLayer.svelte';
    import { PanelPaint, type PaintHandle } from '$lib/vessel/paint';
    import { loadPaint } from '$lib/vessel/overlay';
    import { paintPlan, ventilation } from '$lib/vessel/ventilation';
    import { poseTracker } from '$lib/sim/stores/poseTracker';

    const vessel = $derived($vesselScene.vessel);

    let paint: PanelPaint | null = null;
    let handles: PaintHandle[] = [];

    // A new vessel gets its own paint; the old one's texture and materials go with it.
    $effect(() => {
        const v = vessel;
        if (!v) return;
        const current = new PanelPaint();
        handles = v.painted.map((p) => current.paint(p.mesh, p.flap ? FLAP_COLOUR : FOIL_COLOUR));
        paint = current;
        return () => {
            current.dispose();
            if (paint === current) {
                paint = null;
                handles = [];
            }
        };
    });

    $effect(() => {
        const v = vessel;
        const load = $loadPaint;
        // read only with no load paint: else a ventilation message must not paint again
        const air = load ? null : $ventilation;
        if (!v || !paint) return;
        const plan = paintPlan(load, air, v.painted);
        if (plan.rgba) paint.setColours(plan.rgba);
        plan.modes.forEach((mode, i) => handles[i]?.set(mode));
    });

    useTask(() => {
        if (vessel) poseLinks(vessel.links, tfTracker, poseTracker.currentSimT());
    });
</script>

{#if vessel}
    {#key vessel}
        <T is={vessel.root} />
        <LinkOverlays {vessel} />
        <VortexLayer {vessel} />
    {/key}
{/if}
