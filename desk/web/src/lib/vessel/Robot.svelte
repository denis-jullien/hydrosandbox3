<!--
  Robot — the vessel from its URDF (`vesselDescription`), inside the vessel group through the fixed
  FLU → vessel-frame rotation; joint positions from `/joint_states` applied every frame (URDF joint
  names = actuator names). Foil and flap meshes are painted with the selected overlay signal
  (`viewerOptions.overlaySignal`): per-panel signals through the shared panel texture, per-flap
  signals as a tint per flap mesh by joint name, else the base colour.
-->
<script lang="ts">
    import { T, useTask } from '@threlte/core';
    import { get } from 'svelte/store';
    import { FLAP_COLOUR, FOIL_COLOUR, vesselDescription } from '$lib/vessel/description';
    import { FLU_TO_VESSEL } from '$lib/vessel/frames';
    import LinkOverlays from '$lib/vessel/LinkOverlays.svelte';
    import VortexLayer from '$lib/vessel/VortexLayer.svelte';
    import { PanelPaint, type PaintHandle } from '$lib/vessel/paint';
    import { planOverlay, type OverlaySample } from '$lib/vessel/overlay';
    import { servoTracker } from '$lib/sim/stores/servoTracker';
    import { auxOutputsTracker } from '$lib/sim/stores/auxOutputsTracker';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';

    const description = $derived($vesselDescription.description);

    let paint: PanelPaint | null = null;
    let handles: PaintHandle[] = [];

    // A new description gets its own paint; the old one's texture and materials go with it.
    $effect(() => {
        const d = description;
        if (!d) return;
        const current = new PanelPaint();
        handles = d.painted.map((p) => current.paint(p.mesh, p.flap ? FLAP_COLOUR : FOIL_COLOUR));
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
        const d = description;
        const key = $viewerOptions.overlaySignal;
        const sample = key ? ($auxOutputsTracker.samples.get(key) ?? null) : null;
        if (!d || !paint) return;
        const plan = planOverlay(sample as OverlaySample | null, d.painted);
        if (plan.panelRgba) paint.setColours(plan.panelRgba);
        plan.modes.forEach((m, i) => handles[i]?.set(m.mode, m.rgb));
    });

    useTask(() => {
        const robot = description?.robot;
        if (!robot) return;
        for (const [name, position] of get(servoTracker).positions) {
            if (robot.joints[name]) robot.setJointValue(name, position);
        }
    });
</script>

{#if description}
    {#key description.urdf}
        <T.Group quaternion={FLU_TO_VESSEL.toArray()}>
            <T is={description.robot} />
        </T.Group>
        <LinkOverlays robot={description.robot} />
        <VortexLayer robot={description.robot} />
    {/key}
{/if}
