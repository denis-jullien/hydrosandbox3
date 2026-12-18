<!--
  LinkOverlays — force arrows (F toggles) and the range cone of each radar attached to the links of the
  vessel (`vessel.links[frame]`, the frames of `/fcs/scene`: origin at the body origin, body axes);
  geometry lives in link frames, so the vessel's pose and the `/tf` frames carry them. A cone has its
  apex at the radar point and opens along its boresight (SceneRadar), with the half angle of the run. Objects are added imperatively (Threlte's <T is> would re-parent the link itself).
  Each arrow sits on its wrench's line of action at the surface (the link's visual centre).
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import WingLoadFrames from './WingLoadFrames.svelte';
    import { ConeGeometry, DoubleSide, Group, Mesh, MeshBasicMaterial, Vector3, type Object3D } from 'three';
    import type { VesselModel } from '$lib/vessel/scene';
    import { OVERLAY_LAYER } from '$lib/sim/layers';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { coneShape, createForceArrow, disposeForceArrow, measuredNow, placeCone, radars, setArrowColour, setForceArrow, visualCentre, wingColours, wrenches } from '$lib/vessel/linkOverlays';

    let { vessel }: { vessel: VesselModel } = $props();

    const ECHO = 0x22c55e;
    const DROPOUT = 0xef4444;
    // Unit cone, apex at the origin, opening along +x to x = 1, radius 1 (placeCone sets it to a beam).
    const coneGeometry = new ConeGeometry(1, 1, 24, 1, true).translate(0, -0.5, 0).rotateZ(Math.PI / 2);
    const arrows = new Map<string, Group>();
    const cones = new Map<string, Mesh<ConeGeometry, MeshBasicMaterial>>();
    /** Each surface's visual centre in its link frame, once its meshes have loaded. */
    const centres = new Map<string, Vector3>();
    const ORIGIN = new Vector3();

    function centreOf(frame: string): Vector3 {
        let c = centres.get(frame);
        if (!c) {
            const link = vessel.links[frame];
            link?.updateWorldMatrix(true, true);
            const found = link ? visualCentre(link) : null;
            if (!found) return ORIGIN;                         // until the meshes load: nearest the origin
            centres.set(frame, (c = found));
        }
        return c;
    }

    /** The object of `key` below the link of `frame`, made on first use. */
    function attach<T extends Object3D>(frame: string, make: () => T, into: Map<string, T>, key = frame): T | null {
        const link = vessel.links[frame];
        if (!link) return null;
        let object = into.get(key);
        if (!object) {
            object = make();
            link.add(object);
            into.set(key, object);
        }
        return object;
    }

    // One colour per surface, re-ranked when a new wing reports (the frame order of the scene).
    let coloured = '';
    $effect(() => {
        const show = $viewerOptions.showArrows;
        for (const [frame, { force, torque }] of $wrenches) {
            const arrow = attach(frame, createForceArrow, arrows);
            if (!arrow) continue;
            arrow.visible = show && setForceArrow(arrow, force, torque, centreOf(frame));
        }
        const wings = [...arrows.keys()].sort().join();
        if (wings !== coloured) {
            coloured = wings;
            for (const [frame, colour] of wingColours(arrows.keys(), Object.keys(vessel.links))) setArrowColour(arrows.get(frame)!, colour);
        }
    });

    // One cone per radar, by its name (two radars can be on one frame). A sample with no distance shows
    // no cone; a held or searched value (COASTING, ACQUIRING) is red.
    $effect(() => {
        // a cone whose radar is no longer a beam (a new run without it) is hidden
        const names = new Set($radars.map((b) => b.name));
        for (const [name, cone] of cones) if (!names.has(name)) cone.visible = false;
        for (const beam of $radars) {
            // On the overlay layer only: drawn by the pipeline's own overlay pass after the haze and the underwater
            // fog (over the sky, through the water from below); its depth there is the cone's, for the depth test.
            const cone = attach(beam.frame, () => {
                const m = new Mesh(coneGeometry, new MeshBasicMaterial({ transparent: true, opacity: 0.25, side: DoubleSide }));
                m.layers.set(OVERLAY_LAYER);
                return m;
            }, cones, beam.name);
            if (!cone) continue;
            const shape = coneShape(beam.distance, beam.halfAngle);
            cone.visible = shape !== null;
            if (!shape) continue;
            placeCone(cone, beam, shape);
            cone.material.color.setHex(measuredNow(beam.status) ? ECHO : DROPOUT);
        }
    });

    onDestroy(() => {
        for (const arrow of arrows.values()) disposeForceArrow(arrow);
        for (const cone of cones.values()) { cone.removeFromParent(); cone.material.dispose(); }
        coneGeometry.dispose();
    });
</script>

<WingLoadFrames {vessel} />
