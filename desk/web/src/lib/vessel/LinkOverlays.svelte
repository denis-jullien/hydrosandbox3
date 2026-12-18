<!--
  LinkOverlays — force arrows (F toggles) and range-finder cones attached to the links of the vessel
  (`vessel.links[frame_id]`, the frames of `/fcs/scene`); geometry lives in link frames, so the
  vessel's pose and the `/tf` frames carry them. Objects are added imperatively (Threlte's <T is> would re-parent the link itself).
  Each arrow sits on its wrench's line of action at the surface (the link's visual centre).
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import WingLoadFrames from './WingLoadFrames.svelte';
    import { ConeGeometry, DoubleSide, Group, Mesh, MeshBasicMaterial, Vector3, type Object3D } from 'three';
    import type { VesselModel } from '$lib/vessel/scene';
    import { OVERLAY_LAYER } from '$lib/sim/layers';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { coneShape, createForceArrow, disposeForceArrow, ranges, setArrowColour, setForceArrow, visualCentre, wingColours, wrenches } from '$lib/vessel/linkOverlays';

    let { vessel }: { vessel: VesselModel } = $props();

    const ECHO = 0x22c55e;
    const DROPOUT = 0xef4444;
    // Unit cone, apex at the link origin, opening along +x to x = 1, radius 1.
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

    function attach<T extends Object3D>(frame: string, make: () => T, into: Map<string, T>): T | null {
        const link = vessel.links[frame];
        if (!link) return null;
        let object = into.get(frame);
        if (!object) {
            object = make();
            link.add(object);
            into.set(frame, object);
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

    $effect(() => {
        for (const [frame, r] of $ranges) {
            // On the overlay layer only: drawn by the pipeline's own overlay pass after the haze and the underwater
            // fog (over the sky, through the water from below); its depth there is the cone's, for the depth test.
            const cone = attach(frame, () => {
                const m = new Mesh(coneGeometry, new MeshBasicMaterial({ transparent: true, opacity: 0.25, side: DoubleSide }));
                m.layers.set(OVERLAY_LAYER);
                return m;
            }, cones);
            if (!cone) continue;
            const shape = coneShape(r.range, r.fieldOfView, r.maxRange);
            cone.scale.set(shape.length, shape.radius, shape.radius);
            cone.material.color.setHex(shape.echo ? ECHO : DROPOUT);
        }
    });

    onDestroy(() => {
        for (const arrow of arrows.values()) disposeForceArrow(arrow);
        for (const cone of cones.values()) { cone.removeFromParent(); cone.material.dispose(); }
        coneGeometry.dispose();
    });
</script>

<WingLoadFrames {vessel} />
