// The DEM height (m) under a geodetic point: the z12 Terrarium tile the terrain streams (browser-
// cached; decoded once per tile here, the last few kept), bilinear between the four pixels around the
// point. null when the tile cannot be read (offline): the map anchor then counts the boat as on water.
import { TERRARIUM_URL, decodeTerrarium, lonLatToTile, tileUrl } from './sources';

export const HEIGHT_ZOOM = 12;
const TILE = 256;
const KEEP_TILES = 8;

/** Heights of a size × size tile (row-major), bilinear at the pixel position (fx, fy) — pixel centres
 *  at +0.5 — clamped to the tile. */
export function bilinearHeight(h: ArrayLike<number>, size: number, fx: number, fy: number): number {
    const px = fx - 0.5, py = fy - 0.5;
    const x0 = Math.floor(px), y0 = Math.floor(py), tx = px - x0, ty = py - y0;
    const c = (v: number) => Math.min(size - 1, Math.max(0, v));
    const at = (x: number, y: number) => h[c(y) * size + c(x)];
    const top = at(x0, y0) * (1 - tx) + at(x0 + 1, y0) * tx;
    const bottom = at(x0, y0 + 1) * (1 - tx) + at(x0 + 1, y0 + 1) * tx;
    return top * (1 - ty) + bottom * ty;
}

export type TileHeights = (z: number, x: number, y: number) => Promise<Float32Array>;

/** A tile read not done by then is given up (a hung request must not stall the land checks). */
export const TILE_TIMEOUT_MS = 10000;

/** A Terrarium tile decoded to heights (browser: fetch, ImageBitmap, 2D canvas). */
export const fetchTileHeights: TileHeights = async (z, x, y) => {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), TILE_TIMEOUT_MS);
    try {
        const res = await fetch(tileUrl(TERRARIUM_URL, z, x, y), { signal: abort.signal });
        if (!res.ok) throw new Error(`terrarium ${res.status}`);
        const bitmap = await createImageBitmap(await res.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
        const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
        const g = canvas.getContext('2d', { willReadFrequently: true })!;
        g.drawImage(bitmap, 0, 0);
        bitmap.close();
        const d = g.getImageData(0, 0, canvas.width, canvas.height).data;
        const out = new Float32Array(canvas.width * canvas.height);
        for (let i = 0; i < out.length; i++) out[i] = decodeTerrarium(d[4 * i], d[4 * i + 1], d[4 * i + 2]);
        return out;
    } finally {
        clearTimeout(timer);
    }
};

const caches = new WeakMap<TileHeights, Map<string, Promise<Float32Array>>>();

export async function sampleHeightAt(latDeg: number, lonDeg: number, load: TileHeights = fetchTileHeights): Promise<number | null> {
    const t = lonLatToTile(lonDeg, latDeg, HEIGHT_ZOOM);
    let cache = caches.get(load);
    if (!cache) caches.set(load, (cache = new Map()));
    const key = `${t.x}/${t.y}`;
    let tile = cache.get(key);
    if (!tile) {
        tile = load(HEIGHT_ZOOM, t.x, t.y);
        cache.set(key, tile);
        if (cache.size > KEEP_TILES) cache.delete(cache.keys().next().value!);
    }
    try {
        return bilinearHeight(await tile, TILE, t.fx, t.fy);
    } catch {
        cache.delete(key);
        return null;
    }
}
