<script lang="ts">
    import { onDestroy } from 'svelte';
    import { AxesHelper, Matrix4 } from 'three';
    import type { URDFRobot } from 'urdf-loader';
    import { stripLoadsTracker, loadFramePreview } from '$lib/sim/stores/stripLoadsTracker';
    import { calibrationRotation, DEFAULT_CALIBRATION } from '$lib/sim/stripLoads';

    let { robot }: { robot: URDFRobot } = $props();
    const axes = new AxesHelper(0.3);
    $effect(() => {
        axes.removeFromParent();
        const preview = $loadFramePreview;
        const frame = $stripLoadsTracker.latest?.frames.find((f) => f.wing_link === preview.wing);
        const link = frame ? robot.links[frame.wing_link] : null;
        if (!preview.show || !frame || !link) return;
        const calibration = $stripLoadsTracker.calibrations[frame.wing_link] ?? DEFAULT_CALIBRATION;
        axes.position.set(...frame.datum_link_m.map((v, i) => v + calibration.origin[i]) as [number, number, number]);
        const r = calibrationRotation(calibration);
        const rotation = new Matrix4().set(r[0][0], r[0][1], r[0][2], 0, r[1][0], r[1][1], r[1][2], 0,
            r[2][0], r[2][1], r[2][2], 0, 0, 0, 0, 1);
        axes.quaternion.setFromRotationMatrix(rotation);
        link.add(axes);
    });
    onDestroy(() => { axes.removeFromParent(); axes.dispose(); });
</script>
