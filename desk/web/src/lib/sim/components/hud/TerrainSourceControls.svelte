<!--
  TerrainSourceControls — under the Graphics panel's terrain chip: the terrain source (open data | Google 3D),
  and for Google 3D the token — a Cesium ion token or a Google Maps key (masked, saved in this browser
  only) — and what the layer does.
-->
<script lang="ts" module>
    import type { GoogleTilesStatus } from '$lib/sim/terrain/googleState';

    export function terrainStatusText(status: GoogleTilesStatus, token: string): string {
        if (!token) return 'enter a Cesium ion token or a Google Maps key';
        switch (status.state) {
            case 'loading': return 'loading Google 3D tiles…';
            case 'streaming': return 'Google 3D tiles';
            case 'unlevelled': return 'Google 3D tiles — sea level not found, placed unlevelled';
            case 'error': return `Google 3D failed: ${status.message} — showing the open data`;
            default: return 'loading Google 3D tiles…';
        }
    }
</script>

<script lang="ts">
    import { terrainSource, type TerrainSource } from '$lib/sim/stores/terrainSource';
    import { googleFailedKey, googleTilesStatus } from '$lib/sim/terrain/googleState';

    let showToken = $state(false);
    const SOURCES: { id: TerrainSource; label: string; title: string }[] = [
        { id: 'open', label: 'open data', title: 'AWS Terrarium elevation + aerial imagery (free)' },
        { id: 'google', label: 'Google 3D', title: "Google's Photorealistic 3D Tiles (your Cesium ion token or Google key; quays, buildings, ships)" },
    ];
    function chip(on: boolean): string {
        return `rounded border px-2 py-0.5 ${on ? 'border-sky-400 bg-sky-50 text-sky-900' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`;
    }
    // Choosing a source (again) retries a token that failed: a blip at start-up is not for the session.
    function choose(source: TerrainSource): void {
        googleFailedKey.set(null);
        terrainSource.setSource(source);
    }
    const field = 'min-w-0 flex-1 rounded border border-slate-300 bg-white px-1 py-0.5 font-mono text-slate-900';
</script>

<div class="space-y-1">
    <div class="flex gap-1">
        {#each SOURCES as s (s.id)}
            <button type="button" class={chip($terrainSource.source === s.id)} title={s.title} onclick={() => choose(s.id)}>{s.label}</button>
        {/each}
    </div>
    {#if $terrainSource.source === 'google'}
        <div class="flex gap-1">
            <input class={field} type={showToken ? 'text' : 'password'} autocomplete="off" spellcheck="false"
                placeholder="Cesium ion token or Google Maps key" value={$terrainSource.token}
                onchange={(e) => terrainSource.setToken((e.currentTarget as HTMLInputElement).value)} />
            <button type="button" class={chip(showToken)} aria-label={showToken ? 'Hide the token' : 'Show the token'}
                onclick={() => (showToken = !showToken)}>{showToken ? 'hide' : 'show'}</button>
        </div>
        <div class="text-[11px] text-slate-600">{terrainStatusText($googleTilesStatus, $terrainSource.token)}</div>
    {/if}
</div>
