<!--
  ViewerPanel — the 3D sim viewer as a workspace panel: it renders (every Threlte task, the simulations'
  steps with them) only while `visible`; its shortcuts and manual input's keys too.

  Layout slots:
    top-left      FlightCard (actual → setpoint, manual-input arm chip) + SeaCard (/fcs/plant/sea)
    top-right     ViewerToolbar (F / G / X / V / D / ? chips + help popover)
    bottom-left   ActuatorStrip (surface deflection vs cmd, shaft speeds)
    bottom-right  VortexLegend (the vortex layer's colour key, while on), GoogleAttribution (Google 3D tiles' logo and credits)
    center        Connection / scene-waiting overlays; above the bottom: the vessel's warnings
  Setpoints live in the left sidebar, the manual-input arm chip in the FlightCard (the keyboard /
  gamepad legend in the help popover);
  startManualInputDevices() runs while the panel is mounted (the workspace mounts it once).

  Telemetry sources are wired through individual stores under
  `$lib/sim/stores/`; the Canvas + Scene render the 3D content while
  the cards consume the stores reactively.
-->
<script lang="ts">
    import { onDestroy, onMount } from 'svelte';
    import { Canvas, T } from '@threlte/core';
    import { ACESFilmicToneMapping, AgXToneMapping, PCFShadowMap, Vector3, type Group } from 'three';
    import { environment } from '$lib/sim/stores/environment';
    import { WebGPURenderer } from 'three/webgpu';
    import { telemetry } from '$lib/stores/telemetry';
    import { vesselScene } from '$lib/vessel/scene';
    import Scene from '$lib/sim/components/Scene.svelte';
    import Vessel from '$lib/sim/components/Vessel.svelte';
    import CameraRig from '$lib/sim/components/CameraRig.svelte';
    import FlightCard from '$lib/sim/components/hud/FlightCard.svelte';
    import SeaCard from '$lib/sim/components/hud/SeaCard.svelte';
    import GoogleAttribution from '$lib/sim/components/hud/GoogleAttribution.svelte';
    import LoadLegend from '$lib/vessel/LoadLegend.svelte';
    import VortexLegend from '$lib/vessel/VortexLegend.svelte';
    import VesselWarnings from '$lib/vessel/VesselWarnings.svelte';
    import ActuatorStrip from '$lib/sim/components/hud/ActuatorStrip.svelte';
    import ViewerToolbar from '$lib/sim/components/hud/ViewerToolbar.svelte';
    import WastedOverlay from '$lib/sim/components/hud/WastedOverlay.svelte';
    import { startManualInputDevices } from '$lib/vessel/manualInputDevices';
    import { viewerKey } from '$lib/sim/viewerKeys';
    import { writable } from 'svelte/store';
    import { startSea } from '$lib/waves/store';
    import { checkWebGpu, deviceSampledTextures, deviceWorkgroupStorage, grantedSampledTextures, grantedWorkgroupStorage, type RequiredLimits } from '$lib/sim/webgpu';
    import { REVERSED_DEPTH } from '$lib/sim/depthBuffer';
    import { createFrameLimiter, frameCap } from '$lib/sim/stores/frameCap';
    import { atmosphereError, loadAtmosphere, type AtmosphereRuntime } from '$lib/sim/atmosphere/runtime';
    import { viewerState } from '$lib/sim/viewerGate';
    import RenderPipeline from '$lib/sim/components/RenderPipeline.svelte';
    import { qualitySettings } from '$lib/sim/stores/renderQuality';

    let { visible }: { visible: boolean } = $props();
    // Manual input's keys follow the panel's visibility.
    const keysActive = writable(false);
    $effect(() => keysActive.set(visible));

    let vesselGroup = $state<Group | undefined>(undefined);
    // The camera aims at the centre of the craft at rest (body FSD), from its meshes (design 7.8).
    const aim = $derived.by((): [number, number, number] => {
        const bounds = $vesselScene.vessel?.bounds;
        if (!bounds || bounds.isEmpty()) return [0, 0, 0];
        const c = bounds.getCenter(new Vector3());
        return [c.x, c.y, c.z];
    });
    let gpu = $state<'checking' | 'ok' | string>('checking');
    let requiredLimits: RequiredLimits = {};

    // takram atmosphere runtime: resolved before the canvas mounts (null ⇒ the card says why: viewerGate.ts).
    // Raw: a runtime object is not reactive state (no deep proxy).
    let atmosphere = $state.raw<AtmosphereRuntime | null>(null);
    const view = $derived(viewerState(gpu, atmosphere));
    onDestroy(() => atmosphere?.dispose());

    onMount(() => {
        void Promise.all([
            checkWebGpu(navigator as unknown as Parameters<typeof checkWebGpu>[0]),
            loadAtmosphere(),
        ]).then(([r, atm]) => {
            atmosphere = atm;
            if (r.ok) requiredLimits = r.requiredLimits;
            gpu = r.ok ? 'ok' : r.reason;
        });
    });

    onMount(() => {
        const stopManualInput = startManualInputDevices({ keysActive });
        const stopSea = startSea();

        const onKey = (e: KeyboardEvent) => void viewerKey(e, visible);
        window.addEventListener('keydown', onKey);
        return () => {
            window.removeEventListener('keydown', onKey);
            stopManualInput();
            stopSea();
        };
    });
</script>

<!--
  Tonemapping: AgX (takram's choice, the default) or ACES filmic (Godot 4's), from the Environment
  card. Threlte's Canvas does NOT expose `toneMappingExposure` as a prop: RenderPipeline writes it
  each frame (slider × sun curve × auto exposure). Only `toneMapping` is reactively managed by
  Threlte; exposure writes from child components stick.
-->

<!-- a size container: the list of StartAir is not higher than the panel (cqh) -->
<div class="relative h-full w-full overflow-hidden [container-type:size] select-none bg-gradient-to-b from-sky-200 to-slate-300">

    <div class="w-full h-full">
        {#if view === 'scene' && atmosphere}
        <Canvas
            toneMapping={$environment.toneMapping === 'agx' ? AgXToneMapping : ACESFilmicToneMapping}
            shadows={PCFShadowMap}
            dpr={$qualitySettings.dpr}
            createRenderer={(canvas) => {
                // Native WebGPU (compute needed by later render sub-projects). AA is done in the
                // RenderPipeline, so the canvas itself is not multisampled.
                // ?wakeprof: three's GPU timestamps (the wake's compute time, logged by WaterEffects).
                // The depth buffer reversed and float (sim/depthBuffer.ts): the terrain km out stays sorted.
                const trackTimestamp = new URLSearchParams(window.location.search).has('wakeprof');
                const r = new WebGPURenderer({ canvas, antialias: false, requiredLimits, trackTimestamp, reversedDepthBuffer: REVERSED_DEPTH } as never);
                // The frame-rate cap (stores/frameCap.ts): Threlte runs every task — the simulations' steps
                // and the render — from this loop, so a skipped display frame skips them all.
                // Not visible (an inactive tab, auto-hidden, closed): no frame at all — the GPU is shared with the ROS simulator.
                const limit = createFrameLimiter();
                const setLoop = r.setAnimationLoop.bind(r);
                r.setAnimationLoop = ((cb: ((time: number, frame?: unknown) => void) | null) =>
                    setLoop(cb ? ((time: number, frame?: unknown) => { if (visible && limit(time, $frameCap)) cb(time, frame); }) as never : null)) as never;
                deviceSampledTextures.set(grantedSampledTextures(requiredLimits));
                deviceWorkgroupStorage.set(grantedWorkgroupStorage(requiredLimits));
                atmosphere?.install(r);          // before any material compiles
                void r.init();
                return r;
            }}
        >
            <CameraRig target={vesselGroup} followOffsetBody={aim} />
            <Scene target={vesselGroup} {atmosphere} />
            <Vessel onReady={(g) => (vesselGroup = g)} />
            <RenderPipeline {atmosphere} />
        </Canvas>
        {:else if view === 'sky-failed'}
            <div class="absolute inset-0 flex items-center justify-center bg-slate-900 text-slate-100">
                <div class="max-w-md space-y-2 p-6 font-mono text-sm">
                    <div class="text-base font-semibold">The 3D sky failed to load</div>
                    <div class="break-words text-slate-400">{$atmosphereError ?? 'unknown error'}</div>
                    <div class="text-slate-400">In development this usually follows a dependency re-optimization: reloading fixes it.</div>
                    <button type="button" class="rounded-md border border-slate-500 px-3 py-1 text-slate-100 hover:bg-slate-800" onclick={() => location.reload()}>Reload</button>
                </div>
            </div>
        {:else if view === 'webgpu-missing'}
            <div class="absolute inset-0 flex items-center justify-center bg-slate-900 text-slate-100">
                <div class="max-w-md space-y-2 p-6 font-mono text-sm">
                    <div class="text-base font-semibold">WebGPU required</div>
                    <div class="text-slate-400">{gpu}</div>
                    <div class="text-slate-400">Use Chrome or Edge ≥ 121. On Linux enable Vulkan and
                        <span class="text-slate-200">chrome://flags/#enable-unsafe-webgpu</span>, then check chrome://gpu.</div>
                </div>
            </div>
        {/if}
    </div>

    <!-- Top: flight card + sea card left, the layer / panel / help chips right; in a narrow pane the
         chips keep the top-right corner and the cards move below them (wrap-reverse: the wrapped line
         stacks above, items-end aligns to the top). -->
    <div class="pointer-events-none absolute inset-x-3 top-3 z-20 flex flex-wrap-reverse items-end gap-2">
        <div class="pointer-events-auto flex items-start gap-2">
            <FlightCard />
            <SeaCard />
        </div>
        <div class="pointer-events-auto ml-auto max-w-full">
            <ViewerToolbar />
        </div>
    </div>


    <!-- Bottom-left: actuator bars -->
    <div class="absolute bottom-3 left-3 z-10">
        <ActuatorStrip />
    </div>

    <!-- Bottom-right: the colour keys of the load paint and the vortex layer while they are on; Google's attribution while their 3D
         tiles are the terrain -->
    <div class="absolute right-3 bottom-3 z-10 flex flex-col items-end gap-2">
        <LoadLegend />
        <VortexLegend />
        <GoogleAttribution />
    </div>

    <!-- The map anchor's jump (GTA V "wasted"), over everything but the panels' clicks -->
    <WastedOverlay />

    {#if !$telemetry.connected}
        <div class="absolute inset-0 flex items-center justify-center z-20 pointer-events-none">
            <div class="bg-slate-900/85 text-slate-100 px-4 py-2 rounded font-mono text-sm">
                Waiting for sim connection…
            </div>
        </div>
    {:else if !$vesselScene.vessel || $vesselScene.error}
        <div class="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 z-20 pointer-events-none">
            <div class="bg-slate-900/70 text-slate-200 px-3 py-1.5 rounded font-mono text-xs">
                {$vesselScene.error
                    ? `Vessel scene failed: ${$vesselScene.error}`
                    : $vesselScene.building ? 'Building vessel…' : 'Waiting for /fcs/scene…'}
            </div>
        </div>
    {/if}
    <!-- What of the vessel did not load (a display mesh: ruling R-T10); the vessel is drawn without it -->
    {#if $telemetry.connected && $vesselScene.vessel}
        <VesselWarnings warnings={$vesselScene.vessel.warnings} />
    {/if}
</div>
