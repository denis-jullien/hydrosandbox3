<!--
  Vessel — root container for the vessel of `/fcs/scene` (Robot). Pose comes from poseTracker
  via a Source-engine-style local-sim-clock + interpolation pattern.
  The clock itself lives on `poseTracker` (single source of truth)
  so Water.svelte's `u_wave_t` and boat pose stay phase-locked:

    • Each frame we call `poseTracker.tick(dt)` with the actual frame
      interval. poseTracker advances its `localSimT`, reconciles it toward
      `newestSimT − RENDER_DELAY_S`, and hard-syncs after a dropped frame.
    • `poseTracker.sampleAt(simT)` interpolates the ring buffer
      between bracketing packets — never extrapolates.
    • The water shader reads `poseTracker.currentSimT()` later in
      the same frame (mainStage), so the rendered wave field is the
      same simulated moment as the boat.

  This is the "Entity Interpolation" pattern from Valve's Source SDK
  (Source Multiplayer Networking) — render time intentionally trails
  newest data so interpolation always has bracketing samples.

  The vessel binding (a `Group` ref) is exposed via the prop callback so
  the camera rig can follow it.
-->
<script lang="ts">
    import { T, useStage, useTask, useThrelte } from '@threlte/core';
    import { Group, Vector3, Quaternion } from 'three';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import Robot from '$lib/vessel/Robot.svelte';

    let { onReady }: { onReady?: (group: Group) => void } = $props();

    let group = $state<Group | undefined>(undefined);
    const { mainStage } = useThrelte();

    const samplePos = new Vector3();
    const sampleQuat = new Quaternion();

    // Vessel updates run BEFORE the main stage so CameraRig and Water
    // (in main stage, reading `target.position` and the shared
    // `poseTracker.currentSimT()` clock) see THIS frame's vessel pose
    // and the freshly-ticked sim time.
    const vesselUpdateStage = useStage('vessel-update', { before: mainStage });

    useTask((delta) => {
        if (!group) return;

        // Canonical tick of the shared local sim clock. Water reads
        // `currentSimT()` later in the frame for `u_wave_t`, so boat
        // pose and wave phase stay locked to the same time.
        poseTracker.tick(delta);
        const simT = poseTracker.currentSimT();

        if (poseTracker.sampleAt(samplePos, sampleQuat, simT)) {
            group.position.copy(samplePos);
            group.quaternion.copy(sampleQuat);
        }
    }, { stage: vesselUpdateStage });

    $effect(() => {
        if (group && onReady) onReady(group);
    });
</script>

<T.Group bind:ref={group}>
    <Robot />
</T.Group>
