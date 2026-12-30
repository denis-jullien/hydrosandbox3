<!--
  VortexLayer — the vortex rings of the craft and of its wake (/fcs/view/flow) while the layer is on (B):
  subscribed only then, its lines in the body frame of the scene, so the pose of the vessel carries them.
  Each new message is drawn with the net strength of each line (vortices.ts) over the colour range (fixed,
  or rising at once and falling back over ~2 s); a line of the wake under 1e-3 × the range is not drawn.
  The colours follow the exposure every frame. Never merged with the spectral free-surface wake.
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import { get } from 'svelte/store';
    import { useTask, useThrelte } from '@threlte/core';
    import { bodyFrame, type VesselModel } from './scene';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { VortexLines } from './vortexLines';
    import { dropQuiet, flowSegments, frameMaxGamma, nextRange, noFlow, viewFlow, vortexLegend, type ViewFlowMsg } from './vortices';

    let { vessel }: { vessel: VesselModel } = $props();

    const { renderer } = useThrelte();
    const lines = new VortexLines();
    lines.group.visible = false;

    let latest: ViewFlowMsg | null = null;
    let drawn: ViewFlowMsg | null = null;
    let range = 0;
    let lastAt = 0;

    $effect(() => {
        if (!$viewerOptions.showVortices) return;
        lines.group.visible = true;
        const off = viewFlow.subscribe((m) => { latest = m; });
        return () => {
            off();
            lines.group.visible = false;
            latest = drawn = null;
            range = 0;
            vortexLegend.set(null);
        };
    });
    // The fixed range changed: the current frame drawn again.
    $effect(() => {
        void $viewerOptions.vortexFixedRange;
        drawn = null;
    });

    useTask(() => {
        if (!lines.group.visible) return;
        lines.setExposure((renderer as unknown as { toneMappingExposure: number }).toneMappingExposure);
        const m = latest;
        if (!m || m === drawn) return;
        drawn = m;
        const kinds = flowSegments(vessel.scene.lattice, m);
        if (!kinds) return;
        const link = vessel.links[bodyFrame(vessel)];
        if (lines.group.parent !== link) link.add(lines.group);
        if (noFlow(m)) {
            lines.update(kinds, 0);
            vortexLegend.set('none');
            return;
        }
        const options = get(viewerOptions);
        const now = performance.now();
        range = options.vortexFixedRange ?? nextRange(range, frameMaxGamma(kinds), lastAt ? (now - lastAt) / 1000 : 0);
        lastAt = now;
        lines.update(dropQuiet(kinds, range), range);
        vortexLegend.set({ range, fixed: options.vortexFixedRange !== null });
    });

    onDestroy(() => {
        lines.dispose();
        vortexLegend.set(null);
    });
</script>
