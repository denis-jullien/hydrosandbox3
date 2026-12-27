<!--
  Robot — the vessel of `/fcs/scene` (`vesselScene`), inside the vessel group: its root turns body
  FSD into the vessel frame. Each frame of the craft (link) takes its pose from the `/tf` frames
  `hs/<name>` (tfTracker) at the render clock of the body pose (poseTracker.currentSimT), every
  frame. Foil and flap meshes are painted with the selected overlay signal
  (`viewerOptions.overlaySignal`): per-panel signals through the shared panel texture, per-flap
  signals as a tint per flap mesh by signal name, else the base colour. With no overlay signal the
  air of `/fcs/plant/ventilation` (ventilation.ts) paints the strips.
-->
<script lang="ts">
    import { T, useTask } from '@threlte/core';
    import { FLAP_COLOUR, FOIL_COLOUR, vesselScene } from '$lib/vessel/scene';
    import { poseLinks, tfTracker } from '$lib/vessel/tfTracker';
    import LinkOverlays from '$lib/vessel/LinkOverlays.svelte';
    import VortexLayer from '$lib/vessel/VortexLayer.svelte';
    import { PanelPaint, type PaintHandle } from '$lib/vessel/paint';
    import type { OverlaySample } from '$lib/vessel/overlay';
    import { paintPlan, ventilation } from '$lib/vessel/ventilation';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import { auxOutputsTracker } from '$lib/sim/stores/auxOutputsTracker';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';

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

    // Keep the aux channels subscribed while a signal is selected.
    $effect(() => {
        if ($viewerOptions.overlaySignal === null) return;
        return auxOutputsTracker.acquire();
    });

    $effect(() => {
        const v = vessel;
        const key = $viewerOptions.overlaySignal;
        const sample = key ? ($auxOutputsTracker.samples.get(key) ?? null) : null;
        // read only with no overlay: else a ventilation message must not paint again
        const air = key === null ? $ventilation : null;
        if (!v || !paint) return;
        const plan = paintPlan(key, sample as OverlaySample | null, air, v.painted);
        if (plan.panelRgba) paint.setColours(plan.panelRgba);
        plan.modes.forEach((m, i) => handles[i]?.set(m.mode, m.rgb));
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
