// Streamed terrain around the location: 3d-tiles-renderer's TerrariumMeshPlugin on the ellipsoid,
// textured per tile by the first imagery source that serves it (sources.ts), our WebGPU material on
// every tile (processTileModel, so the tiles renderer disposes it with the tile), tiles fading in and
// out (TilesFadePlugin through our material's dither), placed in the local
// frame and shifted so the DEM's water surface at the location sits on our water plane (y = 0).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DataTexture, Matrix4, type Camera, type Material, type Mesh, type Object3D } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import { TilesRenderer } from '3d-tiles-renderer';
import * as tilesPlugins from '3d-tiles-renderer/plugins';
import { createTerrainMaterial, setTerrainFade, type LuminanceTransfer } from './material';
import { TERRAIN_LAYER } from '$lib/sim/layers';
import { terrainWaterLevel } from './active';
import {
    IMAGERY_CHAIN, IMAGERY_MAX_LEVEL, TERRARIUM_MAX_ZOOM, TERRARIUM_URL, decodeTerrarium, fetchChain, imageryFor, lonLatToTile,
    tileUrl, waterLevelFrom, windowPixels,
} from './sources';

// Untyped in 3d-tiles-renderer 0.5.3.
const { TerrariumMeshPlugin, XYZTilesOverlay, TilesFadePlugin } = tilesPlugins as any;
type XYZTilesOverlay = any;

// Screen-space error target (px): 1 (the plugin's recommendation) streams far more than the haze
// lets anyone see; 4 keeps the shores sharp from the boat.
const ERROR_TARGET = 4;
const WATER_LEVEL_ZOOM = 12;

/** Swaps the plugin's WebGL-only material for ours before the tiles renderer collects the tile's
 *  resources (it then disposes ours with the tile). */
class TerrainMaterialPlugin {
    readonly name = 'FCS_TERRAIN_MATERIAL';
    constructor(private readonly transfer?: LuminanceTransfer) {}
    processTileModel(scene: Object3D): void {
        scene.traverse((o) => {
            const mesh = o as Mesh;
            if (!(mesh as { isMesh?: boolean }).isMesh) return;
            const old = mesh.material as Material & { map?: any; displacementMap?: any; displacementScale?: number; bumpMap?: any };
            if (!old.displacementMap) return;
            mesh.material = createTerrainMaterial(
                { map: old.map ?? null, displacementMap: old.displacementMap, displacementScale: old.displacementScale ?? 1 },
                this.transfer,
            );
            old.map = null;
            old.displacementMap = null;
            old.bumpMap = null;
            old.dispose();
            mesh.castShadow = false;
            mesh.receiveShadow = true;
            mesh.layers.enable(TERRAIN_LAYER);   // the water's reflector sees only this layer
        });
    }
}

/** TilesFadePlugin's material manager for our material: its fade states go to our uniforms (its own
 *  manager patches shaders through onBeforeCompile, which WebGPU ignores). */
class TerrainFadeMaterialManager {
    fading = 0;
    setFade(scene: Object3D | null, fadeIn: number, fadeOut: number): void {
        scene?.traverse((o) => {
            const m = (o as Mesh).material;
            if (m) setTerrainFade(m, fadeIn, fadeOut);
        });
    }
    prepareScene(): void {}
    prepareMaterial(): void {}
    deleteScene(scene: Object3D | null): void {
        this.setFade(scene, 1, 0);
    }
}

export function createFadePlugin(): unknown {
    const plugin = new TilesFadePlugin();
    plugin._fadeMaterialManager = new TerrainFadeMaterialManager();
    return plugin;
}

/** Imagery tiles through the fallback chain (the sources covering the tile); a tile no source serves
 *  gets a flat grey texture. */
function createOverlay(): XYZTilesOverlay {
    const overlay = new XYZTilesOverlay({ url: IMAGERY_CHAIN[0], levels: IMAGERY_MAX_LEVEL + 1 } as never);
    const source = (overlay as any).imageSource;
    source.fetchItem = async ([x, y, level]: [number, number, number], signal: AbortSignal) => {
        try {
            // Through the overlay's fetch (the tiles renderer's download queue: priority, per-host limits).
            const fetchData = (url: string, init?: RequestInit) => source.fetchData(url, init) as Promise<Response>;
            const res = await fetchChain(imageryFor(level, x, y), level, x, y, fetchData, { signal });
            return await source.processBufferToTexture(await res.arrayBuffer());
        } catch (e) {
            if ((e as { name?: string }).name === 'AbortError') throw e;
            const grey = new DataTexture(new Uint8Array([138, 138, 128, 255]), 1, 1);
            grey.needsUpdate = true;
            return grey;
        }
    };
    return overlay;
}

/** The DEM water surface (m) at a location: the lowest of the z12 Terrarium pixels within 2 of it
 *  (≈ 50–70 m: a shore next to the location does not lift the water). */
export async function sampleWaterLevel(latDeg: number, lonDeg: number, signal?: AbortSignal): Promise<number> {
    const t = lonLatToTile(lonDeg, latDeg, WATER_LEVEL_ZOOM);
    const res = await fetch(tileUrl(TERRARIUM_URL, WATER_LEVEL_ZOOM, t.x, t.y), { signal });
    if (!res.ok) throw new Error(`terrarium ${res.status}`);
    const bitmap = await createImageBitmap(await res.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
    const g = canvas.getContext('2d', { willReadFrequently: true })!;
    g.drawImage(bitmap, 0, 0);
    bitmap.close();
    const data = g.getImageData(0, 0, canvas.width, canvas.height).data;
    const heights = windowPixels(t.fx, t.fy, 2).map(([px, py]) => {
        const i = (py * canvas.width + px) * 4;
        return decodeTerrarium(data[i], data[i + 1], data[i + 2]);
    });
    return waterLevelFrom(heights);
}

export class TerrainLayer {
    readonly tiles: TilesRenderer;
    private readonly frameInverse = new Matrix4();
    private readonly lift = new Matrix4();
    private camera: Camera | null = null;
    private request: AbortController | null = null;
    /** The lift the terrain is placed with (null until the water level is known). */
    private placedLift: number | null = null;
    private disposed = false;

    /** transfer: takram's scattering, for the haze on the terrain mirrored in the water. */
    constructor(transfer?: LuminanceTransfer) {
        this.tiles = new TilesRenderer();
        this.tiles.registerPlugin(new TerrariumMeshPlugin({
            url: TERRARIUM_URL,
            maxZoom: TERRARIUM_MAX_ZOOM,
            overlay: createOverlay(),
            applyOverlayTexture: true,
        }) as never);
        this.tiles.registerPlugin(new TerrainMaterialPlugin(transfer) as never);
        this.tiles.registerPlugin(createFadePlugin() as never);
        this.tiles.errorTarget = ERROR_TARGET;
        this.group.matrixAutoUpdate = false;
        this.group.visible = false;             // until the water level is known
    }

    get group(): Object3D {
        return this.tiles.group;
    }

    /** The local frame (world → ECEF, the map anchor applied): re-places the terrain at once with the
     *  known lift — a map-anchor move needs no new water level. */
    setFrame(worldToECEF: Matrix4): void {
        this.frameInverse.copy(worldToECEF).invert();
        if (this.placedLift !== null) this.applyPlacement(this.placedLift);
    }

    /** The location: re-samples the water level (the published level withdrawn until it is known). */
    setLocation(latDeg: number, lonDeg: number, altitudeM: number): void {
        this.request?.abort();
        const request = new AbortController();
        this.request = request;
        terrainWaterLevel.set(null);
        sampleWaterLevel(latDeg, lonDeg, request.signal).then(
            (level) => this.place(request, altitudeM - level, level),
            (e) => {
                if ((e as { name?: string }).name === 'AbortError') return;
                console.warn('[terrain] water level unavailable, using the location altitude', e);
                this.place(request, 0, altitudeM);
            },
        );
    }

    /** Local y of the DEM = its height − the location altitude; lifted so the water level (m, published
     *  for the map anchor's land check) is y = 0. */
    private place(request: AbortController, lift: number, level: number): void {
        if (this.disposed || request !== this.request) return;
        this.placedLift = lift;
        this.applyPlacement(lift);
        this.group.visible = true;
        terrainWaterLevel.set(level);
    }

    private applyPlacement(lift: number): void {
        this.lift.makeTranslation(0, lift, 0);
        this.group.matrix.multiplyMatrices(this.lift, this.frameInverse);
        this.group.matrixWorldNeedsUpdate = true;
    }

    update(camera: Camera, renderer: WebGPURenderer): void {
        if (camera !== this.camera) {
            if (this.camera) this.tiles.deleteCamera(this.camera);
            this.tiles.setCamera(camera);
            this.camera = camera;
        }
        camera.updateMatrixWorld();
        this.tiles.setResolutionFromRenderer(camera, renderer as never);
        this.tiles.update();
    }

    dispose(): void {
        this.disposed = true;
        terrainWaterLevel.set(null);
        this.request?.abort();
        this.group.removeFromParent();
        this.tiles.dispose();
    }
}
