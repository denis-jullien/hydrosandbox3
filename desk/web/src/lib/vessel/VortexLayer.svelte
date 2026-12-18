<!--
  VortexLayer — the lifting line's vortex system (/fcs/vortices) while the layer is on (B): subscribed
  only then, its lines parented to the message's frame link (base_link_fsd, in the URDF), so the robot's
  pose carries them and no axis is handled here. Each new message is split by kind (coincident segments
  summed unless raw) and recoloured over the colour range (fixed, or rising at once and falling back over
  ~2 s); summed buffer memory (kinds 3–4) under 1e-3 × the range is not drawn (it cancels in steady
  flight); the colours follow the exposure every frame. Never merged with the spectral free-surface wake.
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import { get } from 'svelte/store';
    import { useTask, useThrelte } from '@threlte/core';
    import type { URDFRobot } from 'urdf-loader';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { VortexLines } from './vortexLines';
    import { dropQuietMemory, frameMaxGamma, nextRange, segmentsByKind, vortexLegend, vortexMessages, type VortexMessage } from './vortices';

    let { robot }: { robot: URDFRobot } = $props();

    const { renderer } = useThrelte();
    const lines = new VortexLines();
    lines.group.visible = false;
    const DEFAULT_FRAME = 'base_link_fsd';

    let latest: VortexMessage | null = null;
    let drawn: VortexMessage | null = null;
    let range = 0;
    let lastAt = 0;
    let missingFrame = '';

    $effect(() => {
        if (!$viewerOptions.showVortices) return;
        lines.group.visible = true;
        const off = vortexMessages.subscribe((m) => { latest = m; });
        return () => {
            off();
            lines.group.visible = false;
            latest = drawn = null;
            range = 0;
            vortexLegend.set(null);
        };
    });
    // Raw / fixed changed: the current frame drawn again.
    $effect(() => {
        void $viewerOptions.vortexRaw;
        void $viewerOptions.vortexFixedRange;
        drawn = null;
    });

    useTask(() => {
        if (!lines.group.visible) return;
        lines.setExposure((renderer as unknown as { toneMappingExposure: number }).toneMappingExposure);
        const m = latest;
        if (!m || m === drawn) return;
        const frame = (m as { header?: { frame_id?: string } }).header?.frame_id || DEFAULT_FRAME;
        const link = robot.links[frame];
        if (!link) {
            if (missingFrame !== frame) console.warn(`[vortices] frame ${frame} is not a link of the vessel`);
            missingFrame = frame;
            return;
        }
        if (lines.group.parent !== link) link.add(lines.group);
        const options = get(viewerOptions);
        const kinds = segmentsByKind(m, { raw: options.vortexRaw });
        const now = performance.now();
        range = options.vortexFixedRange ?? nextRange(range, frameMaxGamma(kinds), lastAt ? (now - lastAt) / 1000 : 0);
        lastAt = now;
        // Summed buffer memory that cancelled (steady flight) is not drawn: only the frozen system then.
        if (!options.vortexRaw) dropQuietMemory(kinds, range);
        lines.update(kinds, range);
        vortexLegend.set({ range, fixed: options.vortexFixedRange !== null });
        drawn = m;
    });

    onDestroy(() => {
        lines.dispose();
        vortexLegend.set(null);
    });
</script>
