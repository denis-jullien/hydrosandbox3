<!--
  Graphics settings, the content of the workspace's Graphics drawer (V, the viewer's graphics chip, the
  toolbar's Graphics button).

  Tabs:

    Scene    sun (manual presets + elevation / azimuth, or real time at the location with an
             optional date-time), exposure, clouds, location, terrain (source:
             open data | Google 3D with its key)
    Water    water & effects with the spray's look (opacity, haze, brightness, glint;
             discreet defaults, all at 1 is physical), and the component checks: the trail layer
             on / off, the strut band's grid (auto | 1024² | 2048²), the vortex wake's Γ (raw per horseshoe,
             a fixed colour range)
    Render   render quality, the frame-rate cap (30 | 60 | unlimited, saved) and the effects' switches
             (reflection, bloom, specular AA, temporal AA, ambient occlusion)
-->
<script lang="ts">
    import { environment, SUN_PRESETS, type SunMode, type SunPreset, type ToneMappingMode } from '$lib/sim/stores/environment';
    // Aliased: a bare `location` would shadow window.location in this component.
    import { location as place, LOCATION_PRESETS, parseCoordinateInput, type LocationPreset } from '$lib/sim/stores/location';
    import { effectiveSun } from '$lib/sim/stores/effectiveSun';
    import { takramCloudsUnavailable } from '$lib/sim/atmosphere/cloudsState';
    import { renderQuality, type QualityLevel } from '$lib/sim/stores/renderQuality';
    import { FRAME_CAPS, frameCap } from '$lib/sim/stores/frameCap';
    import { CLOUD_PRESETS } from '$lib/sim/clouds/params';
    import { DEFAULT_SPRAY_LOOK, effectsNote, waterEffects, type SprayLook, type WaterTypeChoice } from '$lib/sim/stores/waterEffects';
    import { viewerOptions, type StrutGrid } from '$lib/sim/stores/viewerOptions';
    import { activeStrut, strutGridStatus } from '$lib/sim/stores/wakeStatus';
    import { canMirrorTerrain, deviceSampledTextures, deviceWorkgroupStorage } from '$lib/sim/webgpu';
    import { RENDER_FEATURES, renderFeatureOverrides, renderFeatures, type RenderFeature } from '$lib/sim/stores/renderFeatures';
    import { mirrorStrength, setMirrorStrength } from '$lib/sim/effects/waterReflection';
    import TerrainSourceControls from './TerrainSourceControls.svelte';
    import VortexSettings from '$lib/vessel/VortexSettings.svelte';

    type TabId = 'scene' | 'water' | 'render';
    const TABS: { id: TabId; label: string }[] = [
        { id: 'scene', label: 'Scene' },
        { id: 'water', label: 'Water' },
        { id: 'render', label: 'Render' },
    ];
    let activeTab = $state<TabId>('scene');

    const PRESETS = Object.keys(SUN_PRESETS) as SunPreset[];
    const LOCATIONS = Object.keys(LOCATION_PRESETS) as LocationPreset[];
    const LEVELS: QualityLevel[] = ['low', 'medium', 'high'];
    const SUN_MODES: SunMode[] = ['manual', 'realtime'];
    const WATER_TYPES_UI: WaterTypeChoice[] = ['auto', 'ocean', 'coastal', 'lake'];
    const EFFECT_SLIDERS: { key: 'spray' | 'foam'; label: string }[] = [{ key: 'spray', label: 'spray' }, { key: 'foam', label: 'foam & wake' }];
    const TONE_MAPPINGS: { id: ToneMappingMode; label: string }[] = [{ id: 'agx', label: 'AgX' }, { id: 'aces', label: 'ACES' }];
    const STRUT_GRIDS: StrutGrid[] = ['auto', 1024, 2048];
    const SPRAY_LOOK: { key: keyof SprayLook; label: string; min: number; title: string }[] = [
        { key: 'opacity', label: 'opacity', min: 0, title: 'how solid the spray reads' },
        { key: 'haze', label: 'haze', min: 0, title: 'the distant, fine-drop mist' },
        { key: 'brightness', label: 'brightness', min: 0.25, title: 'the light the drops scatter (how white)' },
        { key: 'glint', label: 'glint', min: 0, title: 'the sun highlights on the drops' },
    ];
    const FEATURE_LABELS: Record<RenderFeature, [string, string]> = {
        reflection: ['reflection', 'the boat (and the terrain) mirrored in the water'],
        bloom: ['bloom', 'the sun and its glints glow instead of clipping'],
        specularAA: ['specular AA', "the water's ripples widen its highlight where they are finer than a pixel (less sparkle)"],
        traa: ['temporal AA', 'temporal anti-aliasing (less shimmer on the water and thin parts), in place of SMAA / FXAA'],
        ao: ['ambient occlusion', 'contact darkening in the boat\'s creases (the water and terrain excluded)'],
    };

    const realtime = $derived($environment.sunMode === 'realtime');
    // A 2048-point FFT row needs 32 KB of workgroup storage; Low has no strut band.
    const allow2048 = $derived($deviceWorkgroupStorage >= 32768);
    const hasStrut = $derived($renderQuality !== 'low');
    // What the strut band runs (a choice the device cannot run falls back; the wake may be off).
    const strutStatus = $derived(strutGridStatus($viewerOptions.strutGrid, $activeStrut));
    const canMirror = $derived(canMirrorTerrain($deviceSampledTextures));
    // The reflection's strength (a module uniform: its value survives the panel closing).
    let reflStrength = $state(mirrorStrength.value as number);

    function chip(on: boolean): string {
        return [
            'flex-1 rounded-md border px-2 py-1 text-[12px] capitalize transition-colors disabled:opacity-40 disabled:pointer-events-none',
            on ? 'bg-sky-100 border-sky-600 text-sky-900' : 'border-slate-300 text-slate-700 hover:text-slate-950 hover:bg-slate-100',
        ].join(' ');
    }
    const field = 'rounded border border-slate-300 bg-white px-1 py-0.5 font-mono tabular-nums text-slate-900';
    const value = (e: Event) => Number((e.currentTarget as HTMLInputElement).value);
    const text = (e: Event) => (e.currentTarget as HTMLInputElement).value;
    function setCustom(which: 'lat' | 'lon' | 'alt', e: Event) {
        const l = $place;
        const current = which === 'lat' ? l.latitudeDeg : which === 'lon' ? l.longitudeDeg : l.altitudeM;
        const v = parseCoordinateInput(text(e));
        // Emptied / invalid, or clamped back to the stored value: show the stored value again (the
        // store does not change, so the input would not repaint on its own).
        (e.currentTarget as HTMLInputElement).value = String(current);
        if (v === null) return;
        place.setCustom(which === 'lat' ? v : l.latitudeDeg, which === 'lon' ? v : l.longitudeDeg, which === 'alt' ? v : l.altitudeM);
    }
</script>

<div class="flex h-full flex-col bg-white font-sans text-slate-900">
    <div class="flex shrink-0 border-b border-slate-200">
        {#each TABS as tab (tab.id)}
            <button
                type="button"
                class={[
                    'flex-1 px-3 py-2 text-[11px] font-semibold uppercase tracking-wider transition-colors',
                    'border-r border-slate-200 last:border-r-0',
                    activeTab === tab.id ? 'bg-slate-100 text-slate-900' : 'text-slate-600 hover:text-slate-950 hover:bg-slate-100',
                ].join(' ')}
                onclick={() => (activeTab = tab.id)}
                title={`View ${tab.label}`}
            >
                {tab.label}
            </button>
        {/each}
    </div>

    <div class="flex-1 space-y-3 overflow-auto p-4 text-[12px] text-slate-700">
        {#if activeTab === 'scene'}
            <div class="space-y-1">
                <span>sun</span>
                <div class="flex gap-1">
                    {#each SUN_MODES as m (m)}
                        <button type="button" class={chip($environment.sunMode === m)} onclick={() => environment.setSunMode(m)}>
                            {m === 'realtime' ? 'real time' : m}
                        </button>
                    {/each}
                </div>
            </div>
            {#if realtime}
                <label class="block space-y-1">
                    <span>date &amp; time (your browser's time zone; empty = now)</span>
                    <input class="w-full {field}" type="datetime-local"
                        value={$environment.realtimeOverride ?? ''}
                        onchange={(e) => environment.setRealtimeOverride(text(e) || null)} />
                </label>
                <div>sun {$effectiveSun.elevationDeg.toFixed(1)}° · az {$effectiveSun.azimuthDeg.toFixed(0)}°</div>
            {/if}
            <div class="flex gap-1">
                {#each PRESETS as p (p)}
                    <button type="button" class={chip(!realtime && $environment.preset === p)} disabled={realtime}
                        onclick={() => environment.setPreset(p)}>{p}</button>
                {/each}
            </div>
            <label class="block space-y-1">
                <span class="flex justify-between"><span>sun elevation</span><span class="font-mono tabular-nums">{$environment.sunElevationDeg.toFixed(0)}°</span></span>
                <input class="w-full" type="range" min="-5" max="90" step="1" value={$environment.sunElevationDeg} disabled={realtime}
                    oninput={(e) => environment.setSun(value(e), $environment.sunAzimuthDeg)} />
            </label>
            <label class="block space-y-1">
                <span class="flex justify-between"><span>sun azimuth</span><span class="font-mono tabular-nums">{$environment.sunAzimuthDeg.toFixed(0)}°</span></span>
                <input class="w-full" type="range" min="0" max="359" step="1" value={$environment.sunAzimuthDeg} disabled={realtime}
                    oninput={(e) => environment.setSun($environment.sunElevationDeg, value(e))} />
            </label>
            <label class="block space-y-1">
                <span class="flex justify-between"><span>exposure</span><span class="font-mono tabular-nums">{$environment.exposure.toFixed(2)}</span></span>
                <input class="w-full" type="range" min="0.05" max="4" step="0.01" value={$environment.exposure}
                    oninput={(e) => environment.setExposure(value(e))} />
            </label>
            <div class="flex gap-1">
                <button type="button" class={chip($environment.autoExposure)}
                    title="adapt the exposure to the scene brightness (±2 EV)"
                    onclick={() => environment.setAutoExposure(!$environment.autoExposure)}>auto exposure</button>
                {#each TONE_MAPPINGS as t (t.id)}
                    <button type="button" class={chip($environment.toneMapping === t.id)} style="text-transform: none"
                        onclick={() => environment.setToneMapping(t.id)}>{t.label}</button>
                {/each}
            </div>

            <div class="space-y-1">
                <span>clouds</span>
                {#if $takramCloudsUnavailable}
                    <div class="text-amber-800">clouds unavailable</div>
                {/if}
                <div class="flex flex-wrap gap-1">
                    {#each CLOUD_PRESETS as c (c)}
                        <button type="button" class={chip($environment.clouds === c)}
                            onclick={() => environment.setClouds(c)}>{c.replace('-', ' + ')}</button>
                    {/each}
                </div>
            </div>
            <label class="block space-y-1">
                <span class="flex justify-between"><span>cloud coverage</span><span class="font-mono tabular-nums">{Math.round($environment.cloudCoverage * 100)}%</span></span>
                <input class="w-full" type="range" min="0" max="1" step="0.01" value={$environment.cloudCoverage}
                    oninput={(e) => environment.setCloudCoverage(value(e))} />
            </label>

            <div class="space-y-1">
                <span>location</span>
                <div class="flex flex-wrap gap-1">
                    {#each LOCATIONS as l (l)}
                        <button type="button" class={chip($place.preset === l)} onclick={() => place.setPreset(l)}>{l.replace('-', ' ')}</button>
                    {/each}
                    <button type="button" class={chip($place.preset === 'custom')}
                        onclick={() => place.setCustom($place.latitudeDeg, $place.longitudeDeg, $place.altitudeM)}>custom</button>
                </div>
                {#if $place.preset === 'custom'}
                    <div class="grid grid-cols-3 gap-1">
                        <input class={field} type="number" step="0.01" title="latitude °" value={$place.latitudeDeg}
                            onchange={(e) => setCustom('lat', e)} />
                        <input class={field} type="number" step="0.01" title="longitude °" value={$place.longitudeDeg}
                            onchange={(e) => setCustom('lon', e)} />
                        <input class={field} type="number" step="1" title="altitude m" value={$place.altitudeM}
                            onchange={(e) => setCustom('alt', e)} />
                    </div>
                {/if}
            </div>
            <div class="flex gap-1">
                <button type="button" class={chip($environment.terrain)}
                    title="streamed elevation + aerial imagery around the location (online)"
                    onclick={() => environment.setTerrain(!$environment.terrain)}>terrain</button>
            </div>
            {#if $environment.terrain}
                <TerrainSourceControls />
            {/if}
        {:else if activeTab === 'water'}
            <div class="space-y-1">
                <span>water &amp; effects</span>
                {#if $effectsNote}
                    <div class="text-amber-800">{$effectsNote}</div>
                {/if}
                <label class="block space-y-1">
                    <span class="flex justify-between"><span>effects (inspect … realistic)</span><span class="font-mono tabular-nums">{Math.round($waterEffects.master * 100)}%</span></span>
                    <input class="w-full" type="range" min="0" max="1" step="0.01" value={$waterEffects.master}
                        oninput={(e) => waterEffects.update({ master: value(e) })} />
                </label>
                {#each EFFECT_SLIDERS as f (f.key)}
                    <label class="block space-y-1">
                        <span class="flex justify-between"><span>{f.label}</span><span class="font-mono tabular-nums">{Math.round($waterEffects[f.key] * 100)}%</span></span>
                        <input class="w-full" type="range" min="0" max="1" step="0.01" value={$waterEffects[f.key]}
                            oninput={(e) => waterEffects.update({ [f.key]: value(e) })} />
                    </label>
                {/each}
                <label class="block space-y-1">
                    <span class="flex justify-between"><span>spray intensity</span><span>×{$waterEffects.sprayBoost.toFixed(0)}</span></span>
                    <input class="w-full" type="range" min="1" max="50" step="1" value={$waterEffects.sprayBoost}
                        title="on top of the physical spray (race-boat look)" oninput={(e) => waterEffects.update({ sprayBoost: value(e) })} />
                </label>
                <div class="space-y-1">
                    <span class="flex justify-between">
                        <span>spray look</span>
                        <button type="button" class="text-[12px] text-slate-600 hover:text-slate-950 disabled:opacity-40"
                            title="the discreet defaults (all at 1 is the physical look)" onclick={() => waterEffects.update({ sprayLook: DEFAULT_SPRAY_LOOK })}>reset</button>
                    </span>
                    {#each SPRAY_LOOK as k (k.key)}
                        <label class="block space-y-1 pl-2">
                            <span class="flex justify-between"><span>{k.label}</span><span class="font-mono tabular-nums">{$waterEffects.sprayLook[k.key].toFixed(2)}</span></span>
                            <input class="w-full" type="range" min={k.min} max="2" step="0.05" value={$waterEffects.sprayLook[k.key]} title={k.title}
                                oninput={(e) => waterEffects.update({ sprayLook: { ...$waterEffects.sprayLook, [k.key]: value(e) } })} />
                        </label>
                    {/each}
                </div>
                <label class="block space-y-1">
                    <span class="flex justify-between"><span>clarity</span><span class="font-mono tabular-nums">{$waterEffects.clarity.toFixed(2)}×</span></span>
                    <input class="w-full" type="range" min="0.25" max="2" step="0.05" value={$waterEffects.clarity}
                        oninput={(e) => waterEffects.update({ clarity: value(e) })} />
                </label>
                <div class="flex gap-1">
                    {#each WATER_TYPES_UI as t (t)}
                        <button type="button" class={chip($waterEffects.waterType === t)}
                            onclick={() => waterEffects.update({ waterType: t })}>{t}</button>
                    {/each}
                </div>
                <div class="flex items-center gap-2">
                    <button type="button" class={chip($waterEffects.seabed)}
                        onclick={() => waterEffects.update({ seabed: !$waterEffects.seabed })}>seabed</button>
                    <input class="flex-1" type="range" min="3" max="30" step="1" value={$waterEffects.seabedDepthM} title="seabed depth"
                        disabled={!$waterEffects.seabed} oninput={(e) => waterEffects.update({ seabedDepthM: value(e) })} />
                    <span class="w-10 text-right font-mono tabular-nums">{$waterEffects.seabedDepthM} m</span>
                </div>
                <label class="flex items-center gap-2" title="under water: how much the surface's ripples warp what is seen above it">
                    <span class="w-24">warp from below</span>
                    <input class="flex-1" type="range" min="0" max="0.06" step="0.005" value={$waterEffects.surfaceWarp}
                        oninput={(e) => waterEffects.update({ surfaceWarp: value(e) })} />
                    <span class="w-10 text-right font-mono tabular-nums">{$waterEffects.surfaceWarp.toFixed(3)}</span>
                </label>
                <div class="flex items-center gap-1" title="under water: the surface seen from below">
                    <span class="w-24">from below</span>
                    {#each [['ripples', 'the ripples\' mottled light'], ['glints', 'the sun\'s glints through the ripples'], ['mirror', 'the mirror near the waterline']] as [k, tip] (k)}
                        <button type="button" class={chip($waterEffects.below[k as 'ripples'])} title={tip}
                            onclick={() => waterEffects.update({ below: { ...$waterEffects.below, [k]: !$waterEffects.below[k as 'ripples'] } })}>{k}</button>
                    {/each}
                </div>
            </div>

            <div class="space-y-1 border-t border-slate-200 pt-3">
                <span>components (this session)</span>
                <div class="flex gap-1">
                    <button type="button" class={chip($viewerOptions.showTrail)}
                        title="the trail layer on the water: foam, bubbles, the furrow's roughness and depth, landing ripples (it keeps running while hidden)"
                        onclick={viewerOptions.toggleTrail}>trail layer</button>
                </div>
                <VortexSettings />
                <span class="block pt-1">strut grid (2 cm cells)</span>
                <div class="flex gap-1">
                    {#each STRUT_GRIDS as g (g)}
                        <button type="button" class={chip($viewerOptions.strutGrid === g)} style="text-transform: none"
                            disabled={!hasStrut || (g === 2048 && !allow2048)}
                            title={g === 'auto' ? "the quality's default" : `${g}² (${((g * 0.02)).toFixed(0)} m box)`}
                            onclick={() => viewerOptions.setStrutGrid(g)}>{g === 'auto' ? 'auto' : `${g}²`}</button>
                    {/each}
                </div>
                {#if !hasStrut}
                    <div class="text-slate-600">no strut band on Low</div>
                {:else if !allow2048}
                    <div class="text-slate-600">2048² needs 32 KB of workgroup memory (this GPU grants less)</div>
                {/if}
                {#if hasStrut && strutStatus}
                    <div class={$activeStrut === 'off' ? 'text-amber-800' : 'text-slate-600'}>{strutStatus}</div>
                {/if}
            </div>
        {:else if activeTab === 'render'}
            <div class="space-y-1">
                <span>render quality</span>
                <div class="flex gap-1">
                    {#each LEVELS as l (l)}
                        <button type="button" class={chip($renderQuality === l)} onclick={() => renderQuality.set(l)}>{l}</button>
                    {/each}
                </div>
            </div>
            <div class="space-y-1">
                <span>frame rate cap</span>
                <div class="flex gap-1">
                    {#each FRAME_CAPS as c (c)}
                        <button type="button" class={chip($frameCap === c)} onclick={() => frameCap.set(c)}>{c === 0 ? 'unlimited' : `${c} fps`}</button>
                    {/each}
                </div>
            </div>
            <div class="space-y-1 border-t border-slate-200 pt-3">
                <span>effects (this session; lit = on)</span>
                <div class="grid grid-cols-2 gap-1">
                    {#each RENDER_FEATURES as f (f)}
                        <button type="button" class={chip($renderFeatures[f])} style="text-transform: none"
                            disabled={f === 'reflection' && !canMirror} title={FEATURE_LABELS[f][1]}
                            onclick={() => renderFeatureOverrides.setFeature(f, !$renderFeatures[f])}>{FEATURE_LABELS[f][0]}</button>
                    {/each}
                    <button type="button" class={chip(false)} style="text-transform: none" title="back to the quality's defaults"
                        onclick={renderFeatureOverrides.reset}>defaults</button>
                </div>
                {#if !canMirror}
                    <div class="text-slate-600">reflection: this GPU grants too few sampled textures</div>
                {/if}
                <label class="block space-y-1 pt-1">
                    <span class="flex justify-between"><span>reflection strength</span><span class="font-mono tabular-nums">{Math.round(reflStrength * 100)}%</span></span>
                    <input class="w-full" type="range" min="0" max="1" step="0.05" value={reflStrength} disabled={!$renderFeatures.reflection}
                        title="how much of the mirrored boat and terrain replaces the sky's reflection (100 %: a perfect mirror)"
                        oninput={(e) => { reflStrength = value(e); setMirrorStrength(reflStrength); }} />
                </label>
            </div>
        {/if}
    </div>
</div>
