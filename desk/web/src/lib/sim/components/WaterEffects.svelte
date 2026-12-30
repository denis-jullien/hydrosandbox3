<!--
  WaterEffects — the water & effects layers under the Atmosphere sky (sim/effects/): the optics
  from the water type (location or override) and the effective visibility (clarity, inspect); the
  seabed under the boat; the vessel's surface-piercing parts (emitters) stirring the world-locked
  spectral wake and the trail (furrow, foam, bubbles) and the spray — a particle fluid (fluid/: each
  strut's inline sheet, deflected by the hull, landing into the trail and pushing the wave solver) drawn as liquid by the render pipeline; the detail normals'
  strength. Each layer is guarded: a failure drops it with a card note, the water stays.
-->
<script lang="ts">
    import { useStage, useTask, useThrelte } from '@threlte/core';
    import { onDestroy, untrack } from 'svelte';
    import { get } from 'svelte/store';
    import { Matrix4, Vector3, Vector4, type Group } from 'three';
    import type { WebGPURenderer } from 'three/webgpu';
    import type { AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';
    import { effectsNote, waterEffects } from '$lib/sim/stores/waterEffects';
    import { activeStrut } from '$lib/sim/stores/wakeStatus';
    import { sprayLook } from '$lib/sim/effects/fluid/sprayOptics';
    import { location } from '$lib/sim/stores/location';
    import { effectiveSun } from '$lib/sim/stores/effectiveSun';
    import { renderQuality, type QualityLevel } from '$lib/sim/stores/renderQuality';
    import { frameSimDt, poseTracker } from '$lib/sim/stores/poseTracker';
    import { sunDirection } from '$lib/sim/sun';
    import { sea } from '$lib/waves/store';
    import { SeaPatch } from '$lib/waves/patch';
    import { heightBound } from '$lib/waves/sea';
    import { plantRun } from '$lib/vessel/plantRun';
    import { vesselScene } from '$lib/vessel/scene';
    import { effectiveLevels } from '$lib/sim/effects/levels';
    import { resolveWaterType } from '$lib/sim/effects/waterTypes';
    import { applyOptics, runup, trail as trailHooks, wakeBands } from '$lib/sim/effects/waterHooks';
    import { packRunup } from '$lib/sim/effects/trail/runup';
    import { Seabed } from '$lib/sim/effects/seabed';
    import { Emitters, FrameVelocity, type Emitter } from '$lib/sim/effects/emitters';
    import { guardLayer } from '$lib/sim/effects/guard';
    import { detail, detailStrength } from '$lib/sim/effects/detailNormals';
    import { MAX_EMITTERS, SPRAY_BUDGET, sprayRate } from '$lib/sim/effects/sprayMath';
    import { EmissionHistory, INLINE_LAUNCH, feedHistories, spawnGrid } from '$lib/sim/effects/sheet';
    import { HullMap, hullTriangles, vesselPose } from '$lib/sim/effects/hullMap';
    import { FluidSim, SIDE_FLOATS, checkDevice, resumed, sheetLayers, sprayD, withValidation } from '$lib/sim/effects/fluid/fluid';
    import { SpectralWake, wakeForSpray } from '$lib/sim/effects/wake/wake';
    import { hullWet } from '$lib/sim/effects/wake/forcing';
    import { RHO } from '$lib/sim/effects/wake/params';
    import { TrailField } from '$lib/sim/effects/trail/trailField';
    import { TRAIL_SPECS } from '$lib/sim/effects/trail/params';
    import { trailResumed } from '$lib/sim/effects/trail/sources';
    import { wakeHeightFactor } from '$lib/sim/effects/wake/fineTile';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { FluidSurface, fluidComposite, type Illuminance } from '$lib/sim/effects/fluid/surface';

    let { target, atmosphere }: { target?: Group; atmosphere: AtmosphereRuntime } = $props();
    const { scene, renderer, mainStage, renderStage, camera } = useThrelte();
    const gpu = renderer as unknown as WebGPURenderer;

    const levels = $derived(effectiveLevels($waterEffects));
    // The spray look (Graphics panel): the composite's uniforms, live.
    $effect(() => {
        const l = $waterEffects.sprayLook;
        sprayLook.opacity.value = l.opacity;
        sprayLook.haze.value = l.haze;
        sprayLook.brightness.value = l.brightness;
        sprayLook.glint.value = l.glint;
    });
    const waterType = $derived(resolveWaterType($waterEffects.waterType, $location.preset));
    $effect(() => applyOptics(waterType, levels.visibility));
    $effect(() => {
        detail.strength.value = detailStrength(levels.foam, $sea.heightM);
    });

    const dropped = new Set<string>();
    function drop(name: string): void {
        dropped.add(name);
        effectsNote.set(`${[...dropped].join(', ')} unavailable`);
    }

    // Seabed (optional: a failing build or update leaves open water).
    let seabed: Seabed | null = null;
    try {
        seabed = new Seabed();
        scene.add(seabed.mesh);
    } catch (e) {
        console.error('[water effects] seabed unavailable', e);
        drop('seabed');
    }
    const sunDir = new Vector3();
    $effect(() => {
        sunDir.fromArray(sunDirection($effectiveSun.elevationDeg, $effectiveSun.azimuthDeg));
    });
    const runSeabed = guardLayer('seabed', () => {
        seabed?.update({
            x: target?.position.x ?? 0,
            z: target?.position.z ?? 0,
            depthM: $waterEffects.seabedDepthM,
            visible: $waterEffects.seabed,
            seaHeightM: $sea.heightM,
            sunDir,
            renderer: gpu,
        });
    }, (name) => {
        seabed?.dispose();
        seabed = null;
        drop(name);
    });

    // Emitters: built once the vessel's meshes are there (the scene builds asynchronously), rebuilt
    // when its mesh count changes (another vessel).
    const velocity = new FrameVelocity();
    let emitters: Emitters | null = null;
    let meshCount = 0;
    function countMeshes(root: Group): number {
        let n = 0;
        root.traverse((o) => {
            if ((o as { isMesh?: boolean }).isMesh) n++;
        });
        return n;
    }
    // The trail (furrow, foam, bubbles, landing ripples): per quality, guarded.
    let trail: TrailField | null = null;
    let foamWas = 0;
    const runupScratch = new Float32Array(32);
    $effect(() => {
        const spec = TRAIL_SPECS[$renderQuality];
        untrack(() => {
            trail?.dispose();
            trail = null;
            if (dropped.has('trail')) return;
            try {
                trail = new TrailField(spec);
            } catch (e) {
                console.error('[water effects] trail unavailable', e);
                drop('trail');
            }
        });
    });
    /** The sea near the vessel in this frame, shared by the reads of the frame. */
    const seaPatch = new SeaPatch();
    // The vessel's hull map (built with the emitters): the spray hitting the hull is deflected.
    let hullMap: HullMap | null = null;
    // Map frame → vessel (the vessel's up as y), and the map frame's world matrix this frame.
    const hullFrame = new Matrix4();
    const hullPose = new Matrix4();
    // The spray: a particle fluid sized by the quality (none on Low), rebuilt on a change, drawn as
    // liquid by the render pipeline (fluidComposite) while the spray level is above 0 (its `on` uniform).
    let fluid: FluidSim | null = null;
    let sprayWas = 0;
    let surface: FluidSurface | null = null;
    function disposeFluid(): void {
        fluidComposite.surface = null;
        surface?.dispose();
        surface = null;
        fluid?.dispose();
        fluid = null;
    }
    /** The chords of the vessel's struts: they set the size of the spray's particles (sprayD). */
    let strutChords = $state.raw<readonly number[]>([]);
    const spacing = $derived(sprayD(strutChords, SPRAY_BUDGET[$renderQuality] || 1));
    $effect(() => {
        const budget = SPRAY_BUDGET[$renderQuality];
        disposeFluid();
        if (budget === 0 || dropped.has('spray')) return;
        try {
            fluid = new FluidSim(budget, spacing);
            surface = new FluidSurface(fluid, untrack(() => atmosphere).illuminanceAt as Illuminance);
            fluidComposite.surface = surface;       // the render pipeline composites it (on / off by a uniform)
        } catch (e) {
            console.error('[water effects] spray unavailable', e);
            disposeFluid();
            drop('spray');
        }
    });

    // The spectral wake (heights + slopes): per quality, built on the first frame with a GPU device
    // (none yet at mount), rebuilt on a quality change, guarded.
    let spectral: SpectralWake | null = null;
    let spectralQuality: QualityLevel | null = null;
    // The strut grid chosen in the Graphics panel (a change rebuilds the bands, as a quality change).
    const strutGrid = $derived($viewerOptions.strutGrid);
    let spectralStrut: 1024 | 2048 | undefined;
    $effect(() => {
        const q = $renderQuality, g = strutGrid;
        untrack(() => {
            spectral?.dispose();
            spectral = null;
            spectralQuality = q;
            spectralStrut = g === 'auto' ? undefined : g;
        });
    });
    // The Graphics panel's trail check: the water ignores the trail layer (the field keeps running).
    const showTrail = $derived($viewerOptions.showTrail);
    $effect(() => { trailHooks.show.value = showTrail ? 1 : 0; });
    function onSpectralError(message: string): void {
        console.error('[water effects] spectral wake: GPU validation', message);
        spectral?.dispose();
        spectral = null;
        drop('spectral wake');
        activeStrut.set('off');
    }
    // ?wakeprof: the owner and the band uniforms for probes, and three's TSL compute GPU time once a
    // second (the wake bands + the foam grid; the spray is raw WebGPU, not included).
    const wakeProf = typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('wakeprof');   // (location: the store)
    if (wakeProf) (globalThis as any).__wake = {
        spectral: () => spectral, trail: () => trail, surface: () => surface, bands: wakeBands, gpu,
        // GPU ms per inverse FFT (256…2048 where the row fits) and per band frame; stops the render loop (reload after).
        bench: async () => {
            const { timeKernels } = await import('$lib/sim/effects/wake/bench');
            const { FFT } = await import('$lib/sim/effects/wake/fft');
            const { attributeArray } = await import('three/tsl');
            const { deviceWorkgroupStorage } = await import('$lib/sim/webgpu');
            gpu.setAnimationLoop(null);
            await new Promise((r) => setTimeout(r, 300));
            const out: Record<string, number> = {};
            for (const n of [256, 512, 1024, 2048]) {
                if (n * 16 > get(deviceWorkgroupStorage)) continue;       // the row must fit in workgroup storage
                try {
                    const fft = new FFT(n), f = attributeArray(n * n, 'vec4'), s = attributeArray(n * n, 'vec4');
                    out[`fft${n}`] = +(await timeKernels(gpu, fft.build(f, s, true))).toFixed(3);
                    f.value.dispose?.(); s.value.dispose?.();
                } catch (e) { out[`fft${n}`] = Number.NaN; console.warn('[wakeprof] fft', n, e); }
            }
            for (const b of spectral?.bands ?? []) if (b.lastFrame) out[`${b.spec.split}${b.spec.n}`] = +(await timeKernels(gpu, b.frameKernels(b.lastFrame))).toFixed(3);
            return out;
        },
    };
    function ensureSpectral(): SpectralWake | null {
        if (spectral || !spectralQuality || dropped.has('spectral wake')) return spectral;
        const backend = (gpu as any).backend;
        if (!backend?.device) return null;
        checkDevice(backend.device, backend.compatibilityMode === true);
        spectral = withValidation(backend.device, () => new SpectralWake(gpu, spectralQuality!, onSpectralError, spectralStrut), onSpectralError);
        return spectral;
    }
    const runSpectral = guardLayer('spectral wake', () => {
        const t = target;
        if (!t || !ensureSpectral() || !spectral) return;
        spectral.step(gpu, {
            dt: frame.dt, boat: t.position, velocity: velocity.linear, angular: velocity.angular, vessel: t,
            emitters: frame.list, hull: hullMap ? { map: hullMap, pose: hullPose, wet: frame.hullWet } : null,
            seaHeight: seaPatch.height, scene: $vesselScene.vessel?.scene ?? null, densityKgm3: $plantRun?.density_kgm3 ?? RHO,
            depth: $waterEffects.seabed ? $waterEffects.seabedDepthM : Infinity, simT: poseTracker.currentSimT(),
            jumped: frame.jumped, heightOn: wakeHeightFactor(levels.foam, get(viewerOptions).exactSurface) === 1,
            splashOn: levels.spray > 0 && !!fluid && !!spectral?.bands.some((b) => b.spec.split === 'strut'),
        });
    }, (name) => {
        spectral?.dispose();
        spectral = null;
        drop(name);
    });

    // One frame's inputs for the guarded layers (created once so a drop sticks).
    const frame = { list: [] as Emitter[], dt: 0, foam: 0, spray: 0, boost: 1, jumped: false, hullWet: false, center: new Vector3() };
    const runTrail = guardLayer('trail', () => {
        const t = target;
        if (!trail || !t) return;
        trail.step(gpu, {
            dt: frame.dt, boat: t.position, velocity: velocity.linear, speed: Math.hypot(velocity.linear.x, velocity.linear.z),
            struts: frame.list.map((e) => ({ point: e.point, prev: e.prev, chordDir: e.chordDir, chord: e.chord, thickness: e.thickness, flowSpeed: e.flowSpeed })),
            hull: hullMap ? { map: hullMap, pose: hullPose, wet: frame.hullWet } : null,
        });
        // The run-up hump at each strut's leading edge, relative to the fine tile (placed this frame).
        const box = wakeBands.fineBox.value;
        runup.count.value = box.z > 0 ? packRunup(frame.list, box.x, box.y, runupScratch) : 0;
        (runup.items.array as Vector4[]).forEach((v, j) => v.fromArray(runupScratch, 4 * j));
    }, (name) => {
        trailHooks.on.value = 0;
        trail?.dispose();
        trail = null;
        drop(name);
    });

    // Each emitter's inline sheet (the rooster tail): its spawn grid, side + (list order).
    const grids = new Float32Array(MAX_EMITTERS * 2 * SIDE_FLOATS);
    const live: boolean[] = new Array(MAX_EMITTERS).fill(false);
    function fillGrids(list: readonly Emitter[]): void {
        for (let k = 0; k < MAX_EMITTERS; k++) {
            const h = list[k] ? histories[list[k].id] : undefined;
            live[k] = !!h && spawnGrid(h, clock, 1, frame.boost, grids, 2 * k * SIDE_FLOATS, INLINE_LAUNCH);
        }
    }
    const runSpray = guardLayer('spray', () => {
        const cam = camera.current;
        if (!fluid || !surface || !cam) return;
        fillGrids(frame.list);
        fluid.setHull(hullMap, hullPose);
        // Its landings push the wave solver (the strut band's splash buffer); it lands on sea + wake (the
        // exact surface: the sea alone). Foam & wake at 0: the sea alone, and no splash to pile up.
        const sw = wakeForSpray(levels.foam, spectral);
        fluid.splash = sw?.bands.find((b) => b.spec.split === 'strut')?.splashBuffer ?? null;
        fluid.wakeHeights = sw && !get(viewerOptions).exactSurface
            ? {
                buffers: sw.bands.map((b) => b.etaBuffer),
                bands: sw.bands.map((b) => {
                    const slot = b.spec.split === 'broad' ? wakeBands.broad : wakeBands.strut;
                    return { ox: slot.originF64[0], oz: slot.originF64[1], dx: b.spec.dx, n: b.spec.n };
                }),
            }
            : null;
        fluid.deposits = trail ? { bubbles: trail.depositBuffer, ripple: trail.rippleBuffer, dx: trail.dx, n: trail.n, on: (trailHooks.on.value as number) > 0.5 } : null;
        // rate: whether the strut sprays at all (Chapman, above the Froude ramp); the level thins the sheet.
        const ems = frame.list.map((e) => ({ flowSpeed: e.flowSpeed, rate: sprayRate(e), velocity: e.pointVelocity }));
        fluid.step(gpu, frame.center, grids, live, ems, frame.dt, sheetLayers(frame.boost), frame.spray);
        surface.u.sunDir.value.copy(sunDir);
        surface.render(gpu, cam);
    }, (name) => {
        disposeFluid();
        drop(name);
    });

    // Emitters (the vessel's contact points): built once its meshes are there, rebuilt when its mesh
    // count changes or its meshes left it (a reloaded robot), reset after a pose jump.
    let checkIn = 0;
    const runEmitters = guardLayer('emitters', () => {
        const t = target!;
        if (--checkIn <= 0) {
            checkIn = 60;
            const n = countMeshes(t);
            if (n >= 2 && (n !== meshCount || !emitters?.attachedTo(t))) {
                meshCount = n;
                emitters = new Emitters(t);
                strutChords = emitters.strutChords();
                histories.length = 0;
                // The hull as the spray sees it.
                const built = hullTriangles(t);
                hullMap = built && built.tris.length ? new HullMap(built.tris) : null;
                if (built) hullFrame.copy(built.frame);
            }
        }
        if (frame.jumped) {
            emitters?.reset();
            for (const h of histories) h?.clear();
        }
        const seaNow = get(sea);
        seaPatch.begin(seaNow, poseTracker.currentSimT(), t.position.x, t.position.z);
        vesselPose(t, hullFrame, hullPose);
        // Whether the hull touches the sea: tested once here for the wake and the trail (a sum over the
        // sea's components under ~1000 bottom cells while foilborne).
        frame.hullWet = hullMap ? hullWet(hullMap, hullPose, seaPatch.height, heightBound(seaNow)) : false;
        // The contact: sea + the wake read back at the struts (one frame late; the exact surface: the sea).
        const wakeOn = !!spectral?.ready && !get(viewerOptions).exactSurface;
        frame.list = emitters?.update((x, z) => seaPatch.height(x, z) + (wakeOn ? spectral!.heightNear(x, z) : 0), {
            position: t.position, velocity: velocity.linear, angular: velocity.angular,
        }) ?? [];
    }, (name) => {
        emitters = null;
        frame.list = [];
        drop(name);
    });

    // A contact history per emitter (by id): the spray sheets' spawn grids.
    const histories: EmissionHistory[] = [];
    let clock = 0;
    let simWas: number | null = null;

    // After the vessel pose and the water's clock (main stage), before the render.
    const effectsStage = useStage('water-effects', { after: mainStage, before: renderStage });
    let profClock = 0;
    useTask((delta) => {
        if (wakeProf && (profClock += delta) > 1) {
            profClock = 0;
            void gpu.resolveTimestampsAsync('compute').then(() => console.info('[wakeprof] compute', (gpu.info.compute.timestamp ?? 0).toFixed(2), 'ms'));
        }
        runSeabed();
        const t = target;
        if (!t) return;
        // The effects step by the sim time the scene advanced (the boat and the waves index by the render
        // clock): stepped by wall time with the boat's sim-time velocity, the spray flew at full speed
        // beside a boat moving at the sim's pace (0.1–0.8× real time here) — a cloud at the strut.
        const simNow = poseTracker.currentSimT();
        const dt = frameSimDt(simNow, simWas);
        simWas = simNow;
        // Velocity over the sim time the rendered pose advanced (FrameVelocity.updateAt), not the frame's.
        frame.jumped = velocity.updateAt(t.position, t.quaternion, simNow);
        frame.hullWet = false;
        runEmitters();
        frame.dt = dt;
        frame.foam = levels.foam;
        frame.center.copy(t.position);
        if (levels.foam > 0) runSpectral();
        else if (spectral) {
            wakeBands.broad.on.value = 0;
            wakeBands.strut.on.value = 0;
        }
        // The trail after the wake (it reads this frame's fold), before the spray (whose landings it takes next frame).
        if (trail && trailResumed(foamWas, levels.foam)) trail.clear();
        foamWas = levels.foam;
        if (trail && levels.foam > 0) runTrail();
        else {
            trailHooks.on.value = 0;
            runup.count.value = 0;
        }
        frame.spray = levels.spray;
        frame.boost = levels.boost;
        clock += dt;
        feedHistories(frame.list, histories, clock);
        // The spray (level 0: no step, not drawn; back from 0: the frozen pool cleared).
        if (fluid && resumed(sprayWas, levels.spray)) fluid.clear();
        sprayWas = levels.spray;
        if (surface) surface.u.on.value = levels.spray > 0 ? 1 : 0;
        if (fluid && levels.spray > 0) runSpray();
    }, { stage: effectsStage });

    onDestroy(() => {
        trailHooks.on.value = 0;
        detail.strength.value = 0;
        seabed?.dispose();
        trail?.dispose();
        spectral?.dispose();
        disposeFluid();
        effectsNote.set(null);
    });
</script>
