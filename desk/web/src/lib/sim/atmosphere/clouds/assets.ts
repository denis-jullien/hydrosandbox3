// takram three-clouds' precomputed textures (MIT, static/takram-clouds/LICENSE): the Perlin-Worley
// shape volume (128³ R8), the detail volume (32³ R8), the local-weather map (one layer per RGBA
// channel) and the turbulence map; and takram three-geospatial's spatiotemporal blue noise (STBN)
// volume the march jitters its start with (their clouds: "omitting it will make spatial and temporal
// aliasing highly noticeable"). All self-hosted: nothing is fetched online.

import { Data3DTexture, LinearFilter, LinearMipmapLinearFilter, NearestFilter, NoColorSpace, RedFormat, RepeatWrapping, TextureLoader, UnsignedByteType, type Texture } from 'three';

export function parseVolume(buffer: ArrayBuffer, size: number): Data3DTexture {
    const data = new Uint8Array(buffer);
    if (data.length !== size ** 3) throw new Error(`cloud volume: expected ${size ** 3} bytes, got ${data.length}`);
    const t = new Data3DTexture(data, size, size, size);
    t.format = RedFormat;
    t.type = UnsignedByteType;
    t.minFilter = LinearFilter;
    t.magFilter = LinearFilter;
    t.wrapS = t.wrapT = t.wrapR = RepeatWrapping;
    t.colorSpace = NoColorSpace;
    t.needsUpdate = true;
    return t;
}

/** takram three-geospatial's STBN (Spatiotemporal Blue Noise Masks, NVIDIA 2022), 128 × 128 × 64 R8,
 *  vendored from their packages/core/assets (revision 9627216c) as static/takram-clouds/stbn.bin. */
const STBN_W = 128, STBN_H = 128, STBN_D = 64;

export function parseSTBN(buffer: ArrayBuffer): Data3DTexture {
    const data = new Uint8Array(buffer);
    if (data.length !== STBN_W * STBN_H * STBN_D) throw new Error(`STBN: expected ${STBN_W * STBN_H * STBN_D} bytes, got ${data.length}`);
    const t = new Data3DTexture(data, STBN_W, STBN_H, STBN_D);
    t.format = RedFormat;
    t.type = UnsignedByteType;
    t.minFilter = NearestFilter;
    t.magFilter = NearestFilter;
    t.wrapS = t.wrapT = t.wrapR = RepeatWrapping;
    t.colorSpace = NoColorSpace;
    t.needsUpdate = true;
    return t;
}

/** The STBN texel a low-res texel (x, y) reads at a frame: its own column, one layer per frame. */
export const stbnTexel = (x: number, y: number, frame: number): [number, number, number] => [x % STBN_W, y % STBN_H, frame % STBN_D];

/** The STBN volume, or null when it cannot be fetched (the march then falls back to gradient noise). */
export async function loadSTBN(url: string): Promise<Data3DTexture | null> {
    try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return parseSTBN(await res.arrayBuffer());
    } catch (e) {
        console.warn('[clouds] blue noise unavailable, the march jitters with gradient noise:', e);
        return null;
    }
}

export interface CloudTextures {
    shape: Data3DTexture;
    shapeDetail: Data3DTexture;
    localWeather: Texture;
    turbulence: Texture;
    /** null: not fetched (gradient noise instead). */
    stbn: Data3DTexture | null;
}

async function fetchVolume(url: string, size: number): Promise<Data3DTexture> {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`cloud volume ${url}: HTTP ${res.status}`);
    return parseVolume(await res.arrayBuffer(), size);
}

async function loadMap(url: string, mipmaps: boolean): Promise<Texture> {
    const t = await new TextureLoader().loadAsync(url);
    t.wrapS = t.wrapT = RepeatWrapping;
    t.colorSpace = NoColorSpace;
    t.generateMipmaps = mipmaps;
    t.minFilter = mipmaps ? LinearMipmapLinearFilter : LinearFilter;
    t.magFilter = LinearFilter;
    t.needsUpdate = true;
    return t;
}

export async function loadCloudTextures(base: string): Promise<CloudTextures> {
    const [shape, shapeDetail, localWeather, turbulence, stbn] = await Promise.all([
        fetchVolume(`${base}/shape.bin`, 128),
        fetchVolume(`${base}/shape_detail.bin`, 32),
        loadMap(`${base}/local_weather.png`, true),
        loadMap(`${base}/turbulence.png`, false),
        loadSTBN(`${base}/stbn.bin`),
    ]);
    return { shape, shapeDetail, localWeather, turbulence, stbn };
}
