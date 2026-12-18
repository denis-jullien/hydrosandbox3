<!--
  CameraRig — perspective camera + OrbitControls. Follows a target
  Group (the vessel) by translating both the OrbitControls.target AND
  the camera position by the same delta each frame. Preserves the
  user's zoom + orbit state (camera→target offset stays constant).

  The viewer's camera mode (C: cameraFollow.ts) on top: follow turns the camera with the vessel's
  heading (its place relative to the vessel kept, orbit and zoom on top); on board sets it on the
  vessel — above the hull, pitching and rolling with it, the orbit controls off and the wheel zooming
  its field of view — and gives the orbit camera back as it was.

  `followOffsetBody` is a body-FSD offset (forward, starboard, down)
  added to the vessel's origin before the camera aims at it: the viewer
  gives the centre of the craft at rest (`VesselModel.bounds` of
  `/fcs/scene`), so the focus is mid-craft wherever the craft file has
  its origin (the MiniPOC: at the stern).
-->
<script lang="ts">
    import { T, useTask } from '@threlte/core';
    import { OrbitControls } from '@threlte/extras';
    import { Group, Vector3, type PerspectiveCamera } from 'three';
    import type { OrbitControls as OrbitControlsType } from 'three/examples/jsm/controls/OrbitControls.js';
    import { fcsVecToThree } from '$lib/sim/coord';
    import { createCameraModes, eyeAboveHull, localBox, zoomFov, type CameraMode } from '$lib/sim/cameraFollow';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { vesselParts } from '$lib/vessel/parts';
    import { UNDERWATER_POLAR, applyFloor } from '$lib/sim/underwater/cameraLimits';
    import { underwater } from '$lib/sim/underwater/hooks';

    let {
        target,
        // Camera-follow smoothing rate (1/s — alpha per second).
        // Was 4.0 (time constant ~0.25 s) for soft cinematic follow.
        // Bumped to 20.0 (~50 ms) to test whether the residual ~2 Hz
        // visible oscillation is in the vessel pose itself (still
        // visible after this change → pitch resonance / physics) or
        // in the camera lag (oscillation disappears → camera filter
        // was masking something). Set to a large number for snap.
        followLerp = 20.0,
        followOffsetBody = [0, 0, 0] as [number, number, number],
    }: {
        target?: Group | undefined;
        followLerp?: number;
        /** Body-FSD offset (forward, starboard, down) added to vessel origin. */
        followOffsetBody?: [number, number, number];
    } = $props();

    let controls = $state<OrbitControlsType | undefined>(undefined);

    // Pre-compute the offset in three.js frame. Body-frame offset is
    // attached to the vessel, so each frame we rotate it by the
    // vessel's quaternion to get the world-space offset.
    const offsetLocalThree = $derived(
        fcsVecToThree(followOffsetBody[0], followOffsetBody[1], followOffsetBody[2]),
    );

    const modes = createCameraModes();
    let mode: CameraMode = 'free';
    let eye: Vector3 | null = null;       // the on-board eye in the vessel's frame (from its hull)

    /** Above the hull, in the vessel's frame; a craft with no hull (no display mesh): above all its
     *  meshes; null until the vessel is there. */
    function onBoardEye(vessel: Group): Vector3 | null {
        const parts = vesselParts(vessel);
        const meshes = parts.hull.length ? parts.hull : [...parts.surfaces, ...parts.bodies];
        return meshes.length ? eyeAboveHull(localBox(vessel, meshes)) : null;
    }

    // On board, the wheel zooms the field of view (the orbit controls, off, leave it).
    $effect(() => {
        const el = controls?.domElement as HTMLElement | null | undefined;
        const camera = controls?.object as PerspectiveCamera | undefined;
        if (!el || !camera) return;
        const onWheel = (e: WheelEvent) => {
            if (mode !== 'pov') return;
            e.preventDefault();
            camera.fov = zoomFov(camera.fov, e.deltaY);
            camera.updateProjectionMatrix();
        };
        el.addEventListener('wheel', onWheel, { passive: false });
        return () => el.removeEventListener('wheel', onWheel);
    });

    // Scratch vectors reused per frame.
    const offsetWorld = new Vector3();
    const desired = new Vector3();
    const move = new Vector3();

    // Cap on camera dt. Must match Vessel.svelte's MAX_FRAME_DT_S so
    // boat and camera advance by the same time amount per frame even
    // through frame drops — otherwise the camera catches up faster
    // than the boat moves during a skip (alpha ∝ delta), the
    // boat-camera relative offset shifts, and the eye reads it as
    // boat wobble.
    const MAX_FRAME_DT_S = 0.032;

    useTask((rawDelta) => {
        if (!target || !controls) return;
        const delta = Math.min(rawDelta, MAX_FRAME_DT_S);
        // Camera snaps to target every frame (alpha=1). A first-order
        // lerp's steady-state lag is `v·dt/α(dt)` — both numerator
        // and α depend on dt, but α uses exp() while v·dt is linear,
        // so the ratio drifts with dt. With v=8 m/s and dt varying
        // 12–32 ms, the lag varies by ~70 mm frame-to-frame → visible
        // wobble of the boat in screen space. Snap-follow eliminates
        // the filter entirely; the slight loss of cinematic feel is
        // worth the perfectly stable boat-on-screen for a sim viewer.
        const alpha = 1;
        // Rotate the body-frame offset into world space, add to vessel
        // origin to get the focal point we want.
        offsetWorld.copy(offsetLocalThree).applyQuaternion(target.quaternion);
        desired.copy(target.position).add(offsetWorld);
        // Lerp + apply the same delta to both target and camera.
        desired.lerpVectors(controls.target, desired, alpha);
        move.subVectors(desired, controls.target);
        controls.target.add(move);
        controls.object.position.add(move);
        // The camera mode: follow turns the camera with the heading; on board sets it on the vessel.
        const next = $viewerOptions.cameraMode;
        if (next === 'pov' && (mode !== 'pov' || !eye)) eye = onBoardEye(target);
        mode = next;
        const { orbit, aim } = modes.step(mode, target, controls.object as PerspectiveCamera, controls.target, eye);
        controls.enabled = orbit;
        if (aim) controls.update();
        // Under water: never through the seabed (the floor follows the seabed's depth and visibility).
        if (mode !== 'pov' && applyFloor(controls.object, controls.target, underwater.state.floor)) controls.update();
    });
</script>

<T.PerspectiveCamera makeDefault position={[5, 3, 5]} fov={55} near={0.1} far={200000}>
    <OrbitControls
        bind:ref={controls}
        enableDamping={false}
        minDistance={0.5}
        maxDistance={100}
        maxPolarAngle={UNDERWATER_POLAR}
    />
</T.PerspectiveCamera>
