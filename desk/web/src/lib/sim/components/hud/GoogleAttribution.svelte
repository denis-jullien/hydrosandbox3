<!--
  GoogleAttribution — while Google's 3D tiles are shown, the Google Maps logo and the data credits, as the
  Map Tiles policies require, and the Cesium ion logo when they come through ion (Cesium's attribution
  guide); both logos are the official assets, in static/attribution (bottom-right of the viewer: the
  Actuators card holds the bottom-left).
-->
<script lang="ts">
    import { googleAttributions, googleTilesStatus } from '$lib/sim/terrain/googleState';
    import { terrainSource, tilesTokenKind } from '$lib/sim/stores/terrainSource';

    const via = $derived(tilesTokenKind($terrainSource.token));
    const shown = $derived($googleTilesStatus.state === 'streaming' || $googleTilesStatus.state === 'unlevelled');
</script>

{#if shown}
    <!-- the logos on a row, the credits under them: clear of the Actuators card at the bottom-left -->
    <div class="pointer-events-none flex max-w-72 flex-col items-end gap-0.5 rounded bg-slate-900/55 px-2 py-1 text-right text-[10px] leading-tight text-slate-100">
        <div class="flex items-center gap-2">
            <img src="/attribution/google-maps-logo-white.svg" alt="Google Maps" class="h-4 w-auto" />
            {#if via === 'ion'}<img src="/attribution/cesium-ion-credit.png" alt="Cesium ion" class="h-4 w-auto" />{/if}
        </div>
        {#if $googleAttributions}<span>{$googleAttributions}</span>{/if}
    </div>
{/if}
