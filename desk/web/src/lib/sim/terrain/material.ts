// The terrain tiles' material (replaces 3d-tiles-renderer's TerrainLambertMaterial, whose
// onBeforeCompile normals WebGPU ignores): lit like the rest of the scene, displaced by the tile's
// height grid, normals from the height gradient (central differences over one texel, as
// TerrainLambertMaterial, on the undisplaced surface so the slope is counted once), takram cloud
// shadows, and the lake bed discarded where our water covers it (the water refracts what is below).
// Tiles fade in / out with 3d-tiles' TilesFadePlugin (its Bayer dither, driven through setTerrainFade).
// Seen by the water's mirror camera (below the water plane) it adds takram's haze between the water
// surface and itself: the screen pass then hazes camera → water, so the mirrored path is hazed once.
// Every tile shares one node graph (per-tile inputs read from the material through materialReference),
// so a streamed tile reuses the compiled shaders instead of building its own.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { LinearMipmapLinearFilter, Vector2, Vector3, type Texture } from 'three';
import { MeshStandardNodeMaterial } from 'three/webgpu';
import {
    Fn, If, abs, cameraPosition, cross, dFdx, dFdy, dot, faceDirection, floor, length, materialReference, max, mix, mod,
    modelViewMatrix, normalView, normalWorld, normalize, output, positionGeometry, positionLocal, positionPrevious, positionWorld, screenCoordinate, sign, uniform, uv,
    varying, vec2, vec3, vec4,
} from 'three/tsl';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';

type N = any;

export const TERRAIN_FALLBACK_COLOR = 0x8a8a80;
const TERRAIN_ANISOTROPY = 8;
/** A surface this close to level (world normal's up component; ≈ 25°) counts as flat for flatClipHeight. */
const FLAT_NORMAL_Y = 0.9;
// Relative determinant below which the surface is edge-on (tile skirts): keep the surface normal.
const DEGENERATE_DET_EPSILON = 1e-3;

export const terrainUniforms = {
    /** World height below which terrain under the water is discarded (DEM lake surface noise). */
    clipHeight: uniform(0.3),
    /** Google 3D tiles: flat surfaces below this world height are discarded too. Their photographed water
     *  is not flat — measured at Valencia it reads −1…+1.2 m around the level (two photogrammetry levels
     *  and patches), above clipHeight in places; the quays stand at +1.4 m and up, walls and hulls are steep. */
    flatClipHeight: uniform(1.2),
    /** Horizontal reach of the water around `centre` (its far rings end at ≈ 22 km). */
    waterRadius: uniform(21000),
    centre: uniform(new Vector3()),
};

/** takram's scattering between two world points (TSL): transmittance and inscattered luminance. */
export type LuminanceTransfer = (fromWorld: N, toWorld: N) => { transmittance: N; luminance: N };

/** Per-tile inputs, as material properties (materialReference reads them per object). */
interface TerrainProps {
    isTerrainMaterial: true;
    terrainTexel: Vector2;
    terrainFadeIn: number;
    terrainFadeOut: number;
    terrainFadeActive: number;
}
type TerrainMaterial = MeshStandardNodeMaterial & TerrainProps;

export interface TerrainFade { fadeIn: number; fadeOut: number; active: number }

/** The tile fade state of a terrain material (null for other materials). */
export function terrainFade(m: object): TerrainFade | null {
    const t = m as Partial<TerrainProps>;
    return t.isTerrainMaterial ? { fadeIn: t.terrainFadeIn!, fadeOut: t.terrainFadeOut!, active: t.terrainFadeActive! } : null;
}

/** 3d-tiles' fade state for a material: dithered while either value is strictly inside (0, 1)
 *  (their FEATURE_FADE), fully shown otherwise. */
export function setTerrainFade(m: object, fadeIn: number, fadeOut: number): void {
    const t = m as Partial<TerrainProps>;
    if (!t.isTerrainMaterial) return;
    t.terrainFadeIn = fadeIn;
    t.terrainFadeOut = fadeOut;
    const settled = (v: number) => v === 0 || v === 1;
    t.terrainFadeActive = settled(fadeIn) && settled(fadeOut) ? 0 : 1;
}

// 3d-tiles' bayerDither4x4 (adapted from shadertoy Mlt3z8), per pixel, in (0, 1).
const bayer2 = (v: N): N => mod(v.y.mul(3).add(v.x.mul(2)), 4);
const fadeDither = (): N => {
    const p: N = floor(mod(screenCoordinate.xy, 4));
    return bayer2(mod(p, 2)).mul(4).add(bayer2(floor(mod(p, 4).mul(0.5)))).add(0.5).div(16);
};

/** The under-water discard (our water covers it within its reach) and the tile fade's dither, one node
 *  for all Terrarium tiles and one for all Google tiles, which also drop flat surfaces up to
 *  flatClipHeight (their photographed water). */
function createTerrainMask(flatWater = false): N {
    const u = terrainUniforms;
    let low: N = positionWorld.y.lessThan(u.clipHeight);
    if (flatWater) low = low.or(positionWorld.y.lessThan(u.flatClipHeight).and(normalWorld.y.greaterThan(FLAT_NORMAL_Y)));
    const underWater = low.and(length(positionWorld.xz.sub(u.centre.xz)).lessThan(u.waterRadius));
    const fadeIn: N = materialReference('terrainFadeIn', 'float');
    const fadeOut: N = materialReference('terrainFadeOut', 'float');
    const fadeActive: N = materialReference('terrainFadeActive', 'float');
    const dither = fadeDither();
    const faded = fadeActive.greaterThan(0.5).and(dither.greaterThanEqual(fadeIn).or(dither.lessThan(fadeOut)));
    return underWater.or(faded).not();
}
let terrainMask: N | null = null;
let tileMask: N | null = null;
const sharedMask = (): N => (terrainMask ??= createTerrainMask());
const sharedTileMask = (): N => (tileMask ??= createTerrainMask(true));

interface Surface { normalNode: N; maskNode: N; positionNode: N }

function createSurface(): Surface {
    const heightMap: N = materialReference('displacementMap', 'texture');
    const scale: N = materialReference('displacementScale', 'float');
    const texel: N = materialReference('terrainTexel', 'vec2');
    // The height at an offset from the fragment's uv (BumpMapNode's sampling pattern).
    const height = (offset: N): N => heightMap.isolate()
        .context({ getUV: (t: N) => (t.uvNode || uv()).add(offset), forceUVContext: true }).x;
    const baseView: N = varying(modelViewMatrix.mul(vec4(positionGeometry, 1)).xyz, 'v_terrainBaseView');
    const normalNode = Fn(() => {
        const st: N = uv();
        const dx = vec2(texel.x, 0);
        const dy = vec2(0, texel.y);
        const gradU = height(dx).sub(height(dx.negate())).div(texel.x.mul(2));
        const gradV = height(dy).sub(height(dy.negate())).div(texel.y.mul(2));
        const dSTdx: N = dFdx(st);
        const dSTdy: N = dFdy(st);
        const dBx = scale.mul(gradU.mul(dSTdx.x).add(gradV.mul(dSTdx.y)));
        const dBy = scale.mul(gradU.mul(dSTdy.x).add(gradV.mul(dSTdy.y)));
        const sigmaX: N = dFdx(baseView);
        const sigmaY: N = dFdy(baseView);
        const n: N = normalView;
        const r1 = cross(sigmaY, n);
        const r2 = cross(n, sigmaX);
        const det = dot(sigmaX, r1).mul(faceDirection).toVar();
        const out = n.toVar();
        If(abs(det).greaterThanEqual(length(sigmaX).mul(length(sigmaY)).mul(DEGENERATE_DET_EPSILON)), () => {
            const grad = sign(det).mul(r1.mul(dBx).add(r2.mul(dBy)));
            out.assign(normalize(abs(det).mul(n).sub(grad)));
        });
        return out;
    })();

    const maskNode = sharedMask();
    // Motion vectors (TRAA): three takes the previous position from the undisplaced geometry
    // (VelocityNode: positionPrevious = positionGeometry) and the current one after the displacement, so
    // the heights (up to kilometres) read as tens of pixels of motion and TRAA dropped the terrain's
    // history (it vibrated by its jitter). The terrain is static: its previous position is the displaced
    // one (positionNode runs after the displacement), as three's instancing and batching assign theirs.
    const positionNode = Fn(() => {
        positionPrevious.assign(positionLocal);
        return positionLocal;
    })();
    return { normalNode, maskNode, positionNode };
}

function createMirrorHaze(transfer: LuminanceTransfer): N {
    return Fn(() => {
        const o: N = output;
        const out = vec4(o).toVar();
        // Only the water's mirror camera is below the water plane (the orbit camera stays above).
        If(cameraPosition.y.lessThan(0), () => {
            // Where the mirrored ray meets the water plane (y = 0), towards this fragment.
            const t = cameraPosition.y.negate().div(max(positionWorld.y.sub(cameraPosition.y), 1e-3));
            const surface = mix(cameraPosition, positionWorld, t.clamp(0, 1));
            const haze = transfer(vec3(surface.x, 0, surface.z), positionWorld);
            out.assign(vec4(vec3(o.rgb).mul(haze.transmittance).add(haze.luminance), o.a));
        });
        return out;
    })();
}

let surface: Surface | null = null;
const mirrorHazes = new WeakMap<LuminanceTransfer, N>();
function mirrorHazeFor(transfer: LuminanceTransfer): N {
    let n = mirrorHazes.get(transfer);
    if (!n) mirrorHazes.set(transfer, (n = createMirrorHaze(transfer)));
    return n;
}

export interface TerrainMaps {
    map: Texture | null;
    displacementMap: Texture;
    displacementScale: number;
}

export function createTerrainMaterial({ map, displacementMap, displacementScale }: TerrainMaps, transfer?: LuminanceTransfer): MeshStandardNodeMaterial {
    const m = new MeshStandardNodeMaterial({ roughness: 1, metalness: 0 }) as TerrainMaterial;
    m.name = 'Terrain';
    if (map) {
        // The overlay's imagery comes with a mipmapped filter but no mipmaps (level 0 only): distant
        // fields were undersampled — aliasing that crawled in motion. Mipmapped, filtered anisotropically
        // for the grazing views of distant slopes.
        map.generateMipmaps = true;
        map.minFilter = LinearMipmapLinearFilter;
        map.anisotropy = TERRAIN_ANISOTROPY;
        map.needsUpdate = true;
        m.map = map;
    } else m.color.setHex(TERRAIN_FALLBACK_COLOR);
    m.displacementMap = displacementMap;
    m.displacementScale = displacementScale;
    m.receivedShadowNode = cloudReceivedShadow;
    const img = displacementMap.image as { width: number; height: number };
    m.isTerrainMaterial = true;
    m.terrainTexel = new Vector2(1 / img.width, 1 / img.height);
    m.terrainFadeIn = 1;
    m.terrainFadeOut = 0;
    m.terrainFadeActive = 0;
    surface ??= createSurface();
    m.normalNode = surface.normalNode;
    m.maskNode = surface.maskNode;
    m.positionNode = surface.positionNode;
    m.outputNode = transfer ? mirrorHazeFor(transfer) : null;
    return m;
}

/** A Google 3D tile's material (takram's example lights them too): its texture on a rough dielectric lit
 *  by the scene (takram's AtmosphereLight: the sim's sun and sky), receiving the cloud shadows, clipped
 *  under our water with their flat photographed water, faded as the terrain, mirror-hazed; no
 *  displacement (the mesh is the shape). */
export function createTileMaterial(map: Texture | null, transfer?: LuminanceTransfer): MeshStandardNodeMaterial {
    const m = new MeshStandardNodeMaterial({ roughness: 1, metalness: 0 }) as TerrainMaterial;
    m.name = 'Terrain tile';
    if (map) {
        map.generateMipmaps = true;
        map.minFilter = LinearMipmapLinearFilter;
        map.anisotropy = TERRAIN_ANISOTROPY;
        map.needsUpdate = true;
        m.map = map;
    } else m.color.setHex(TERRAIN_FALLBACK_COLOR);
    m.receivedShadowNode = cloudReceivedShadow;
    m.isTerrainMaterial = true;
    m.terrainTexel = new Vector2();          // unused here (no height grid)
    m.terrainFadeIn = 1;
    m.terrainFadeOut = 0;
    m.terrainFadeActive = 0;
    m.maskNode = sharedTileMask();
    m.outputNode = transfer ? mirrorHazeFor(transfer) : null;
    return m;
}
