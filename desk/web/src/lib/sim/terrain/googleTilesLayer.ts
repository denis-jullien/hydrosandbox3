// Google's Photorealistic 3D Tiles as the terrain (the terrain source 'google'), as takram's vanilla
// WebGPU example (three-geospatial, MIT) renders them under their atmosphere: signed in with the user's
// token (through Cesium ion, asset 2275207, or a Google key directly), Draco-decoded, compressed, creased normals (the tiles carry none), our lit tile material (the
// terrain's under-water discard, fade and mirror haze). Placed in the local frame and lifted so Google's
// sea at the location is our water plane (y = 0): hidden until the sea probes find it — at the location's
// world point (the map anchor), once its tiles are in at full detail and the reading holds still.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, PerspectiveCamera, Raycaster, Vector3, type Camera, type Material, type Mesh, type Object3D } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import { toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { TilesRenderer } from '3d-tiles-renderer';
import * as tilesPlugins from '3d-tiles-renderer/plugins';
import { createTileMaterial, type LuminanceTransfer } from './material';
import { createFadePlugin, sampleWaterLevel } from './terrainLayer';
import { terrainWaterLevel } from './active';
import { googleAttributions, googleFailedKey, googleTilesStatus } from './googleState';
import { SEA_PROBES, seaLiftFrom } from './googleLevel';
import { TERRAIN_LAYER } from '$lib/sim/layers';
import { get } from 'svelte/store';
import { mapAnchor, type XZ } from '$lib/sim/stores/mapAnchor';
import { tilesTokenKind } from '$lib/sim/stores/terrainSource';

const { CesiumIonAuthPlugin, GoogleCloudAuthPlugin, GLTFExtensionsPlugin, TileCompressionPlugin } = tilesPlugins as any;

export const GOOGLE_TILES_URL = 'https://tile.googleapis.com/v1/3dtiles/root.json';
/** Google Photorealistic 3D Tiles on Cesium ion. */
export const GOOGLE_ION_ASSET = '2275207';
const DRACO_DECODERS = 'https://www.gstatic.com/draco/v1/decoders/';
const CREASE_ANGLE = (30 * Math.PI) / 180;
const LEVEL_EVERY_MS = 1000;
/** Levelling attempts (one a second, counted once the root tileset is in: a page frozen by shader
 *  compiles, or a slow sign-in, spends none) before placing it anyway. */
const LEVEL_GIVE_UP_ATTEMPTS = 30;
/** Two readings this close, with nothing left to load, are the sea (not a coarse tile about to refine). */
const SETTLED_M = 0.05;
// The camera the tiles refine for over the location while levelling, wherever the view is: 400 m up
// (above the tiles' sea before the lift — the geoid, −106…+85 m), a 15° view (±45 m at the sea), 2048 px.
const PROBE_CAMERA_Y = 400;
const PROBE_CAMERA_FOV = 15;
const PROBE_CAMERA_PX = 2048;
const ATTRIBUTIONS_EVERY_MS = 500;

/** Google's sea height (local y) under (x, z), or null where no tile is hit. */
export type SeaProbe = (group: Object3D, x: number, z: number) => number | null;
const down = new Vector3(0, -1, 0);
export const raycastSea: SeaProbe = (group, x, z) => {
    group.updateWorldMatrix(true, true);
    const hit = new Raycaster(new Vector3(x, 5000, z), down, 0, 10000).intersectObject(group, true)[0];
    return hit ? hit.point.y : null;
};

let draco: DRACOLoader | null = null;
const dracoLoader = () => (draco ??= new DRACOLoader().setDecoderPath(DRACO_DECODERS));

/** Every tile mesh: creased normals, our lit material in place of the glTF one (which is disposed). */
class TileMaterialPlugin {
    readonly name = 'FCS_TILE_MATERIAL';
    constructor(private readonly transfer?: LuminanceTransfer) {}
    processTileModel(scene: Object3D): void {
        scene.traverse((o) => {
            const mesh = o as Mesh;
            if (!(mesh as { isMesh?: boolean }).isMesh) return;
            const geometry = mesh.geometry;
            mesh.geometry = toCreasedNormals(geometry, CREASE_ANGLE);
            if (mesh.geometry !== geometry) geometry.dispose();
            const old = mesh.material as Material & { map?: any };
            mesh.material = createTileMaterial(old.map ?? null, this.transfer);
            old.map = null;
            old.dispose();
            mesh.castShadow = false;
            mesh.receiveShadow = true;
            mesh.layers.enable(TERRAIN_LAYER);
        });
    }
}

export class GoogleTilesLayer {
    readonly tiles: TilesRenderer;
    private readonly frameInverse = new Matrix4();
    private readonly lift = new Matrix4();
    private readonly probe: (group: Object3D, x: number, z: number) => number | null;
    private readonly now: () => number;
    private readonly anchor: () => XZ;
    private readonly probeCamera = new PerspectiveCamera(PROBE_CAMERA_FOV, 1, 1, 2000);
    private camera: Camera | null = null;
    private placedLift: number | null = null;
    /** Levelling runs from update() — the viewer's frames, when its tiles stream too (a hidden viewer or a
     *  background tab renders none: no reading of stale tiles, no give-up spent). */
    private levelling = false;
    private lastLevelAt = 0;
    private disposed = false;
    private levelAttempts = 0;
    private previousReading: number | null = null;
    private latestReading: number | null = null;
    private lastAttributions = 0;
    private request: AbortController | null = null;

    constructor(token: string, options: { transfer?: LuminanceTransfer; probe?: SeaProbe; now?: () => number; anchor?: () => XZ } = {}) {
        this.probe = options.probe ?? raycastSea;
        this.now = options.now ?? (() => performance.now());
        this.anchor = options.anchor ?? (() => get(mapAnchor));
        this.probeCamera.rotation.set(-Math.PI / 2, 0, 0);   // straight down
        this.tiles = new TilesRenderer(GOOGLE_TILES_URL);
        // ion answers with Google's root and a key, and registers Google's session plugin itself.
        const auth = { apiToken: token, autoRefreshToken: true, useRecommendedSettings: true };
        this.tiles.registerPlugin(tilesTokenKind(token) === 'ion'
            ? new CesiumIonAuthPlugin({ ...auth, assetId: GOOGLE_ION_ASSET })
            : new GoogleCloudAuthPlugin(auth));
        this.tiles.registerPlugin(new GLTFExtensionsPlugin({ dracoLoader: dracoLoader() }));
        this.tiles.registerPlugin(new TileCompressionPlugin());
        this.tiles.registerPlugin(new TileMaterialPlugin(options.transfer) as never);
        this.tiles.registerPlugin(createFadePlugin() as never);
        this.tiles.addEventListener('load-error', (e: any) => {
            // one tile failing is the renderer's business; a replaced layer's root failing is nobody's
            if (e.tile !== null || this.disposed) return;
            googleTilesStatus.set({ state: 'error', message: e.error instanceof Error ? e.error.message : String(e.error) });
            googleFailedKey.set(token);            // the open data mounts until the token changes
        });
        this.group.matrixAutoUpdate = false;
        this.group.visible = false;               // until levelled
        googleTilesStatus.set({ state: 'loading' });
        googleAttributions.set('');
    }

    get group(): Object3D {
        return this.tiles.group;
    }

    setFrame(worldToECEF: Matrix4): void {
        this.frameInverse.copy(worldToECEF).invert();
        this.applyPlacement(this.placedLift ?? 0);
    }

    /** The location: hidden and re-levelled there; the DEM water level published for the map anchor's
     *  land check, as the open-data terrain does. */
    setLocation(latDeg: number, lonDeg: number, altitudeM: number): void {
        this.placedLift = null;
        this.group.visible = false;
        this.applyPlacement(0);
        this.startLevelling();
        this.request?.abort();
        const request = new AbortController();
        this.request = request;
        terrainWaterLevel.set(null);
        const current = () => request === this.request && !this.disposed;
        sampleWaterLevel(latDeg, lonDeg, request.signal).then(
            (level) => current() && terrainWaterLevel.set(level),
            (e) => {
                if ((e as { name?: string }).name !== 'AbortError' && current()) terrainWaterLevel.set(altitudeM);
            },
        );
    }

    private startLevelling(): void {
        this.levelling = true;
        this.lastLevelAt = this.now();
        this.levelAttempts = 0;
        this.previousReading = this.latestReading = null;
        this.placeProbeCamera(this.anchor());
        this.tiles.setCamera(this.probeCamera);
        this.tiles.setResolution(this.probeCamera, PROBE_CAMERA_PX, PROBE_CAMERA_PX);
    }

    private placeProbeCamera(at: XZ): void {
        this.probeCamera.position.set(at.x, PROBE_CAMERA_Y, at.z);
        this.probeCamera.updateMatrixWorld();
    }

    /** One reading around the location's world point (the anchor moves it); placed once two idle readings
     *  agree, or at the give-up with the latest reading (unlevelled without any). */
    private tryLevel(): void {
        if (this.tiles.root) this.levelAttempts++;       // signing in (no tileset yet) is not an attempt
        const at = this.anchor();
        this.placeProbeCamera(at);
        const hits = SEA_PROBES.map(([dx, dz]) => this.probe(this.group, at.x + dx, at.z + dz)).filter((h): h is number => h !== null);
        const reading = seaLiftFrom(hits);
        const s = (this.tiles as unknown as { stats: { queued: number; downloading: number; parsing: number } }).stats;
        const idle = s.queued + s.downloading + s.parsing === 0;
        const settled = idle && reading !== null && this.previousReading !== null && Math.abs(reading - this.previousReading) <= SETTLED_M;
        this.previousReading = idle ? reading : null;
        if (reading !== null) this.latestReading = reading;
        if (settled) this.place(reading, 'streaming');
        else if (this.levelAttempts >= LEVEL_GIVE_UP_ATTEMPTS) {
            const latest = this.latestReading;
            this.place(latest ?? 0, latest === null ? 'unlevelled' : 'streaming');
        }
    }

    private place(lift: number, state: 'streaming' | 'unlevelled'): void {
        this.placedLift = lift;
        this.applyPlacement(lift);
        this.group.visible = true;
        this.stopLevelling();
        googleTilesStatus.update((s) => (s.state === 'error' ? s : { state }));
    }

    private stopLevelling(): void {
        this.levelling = false;
        this.tiles.deleteCamera(this.probeCamera);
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
        const t = this.now();
        if (this.levelling && t - this.lastLevelAt >= LEVEL_EVERY_MS) {
            this.lastLevelAt = t;
            this.tryLevel();
        }
        if (t - this.lastAttributions > ATTRIBUTIONS_EVERY_MS) {
            this.lastAttributions = t;
            const text = this.tiles.getAttributions().filter((a: any) => a.type === 'string').map((a: any) => a.value).join(' ');
            googleAttributions.set(text);
        }
    }

    dispose(): void {
        this.disposed = true;
        this.stopLevelling();
        this.request?.abort();
        terrainWaterLevel.set(null);
        // An error stays (the panel says why the open data shows); anything else is over.
        googleTilesStatus.update((s) => (s.state === 'error' ? s : { state: 'idle' }));
        googleAttributions.set('');
        this.group.removeFromParent();
        this.tiles.dispose();
    }
}
