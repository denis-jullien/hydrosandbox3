// Procedural seamless tangent-space normal maps that mirror Godot's
// NoiseTexture2D + FastNoiseLite pipeline byte-for-byte.
//
// Each texture is built by:
//   1. Initialising a FastNoiseLite instance with the exact Godot
//      tscn parameters (NoiseType, FractalType, freq, lacunarity,
//      gain, weighted_strength, seed).
//   2. Sampling into an (size + skirt) × (size + skirt) heightmap so
//      a blend-skirt seamless wrap can be applied at the edges
//      (replicates Godot's `seamless=true` + `seamless_blend_skirt`).
//   3. Cropping to (size × size) and running Godot's
//      `bump_map_to_normal_map(bump_strength)` — central difference
//      gradient × bump_strength × 0.5, normalised, encoded `n*0.5+0.5`.
//
// The output is a `DataTexture` with `RepeatWrapping` so the water
// shader can sample at `xz / period` and tile any spatial frequency
// without visible seams.
//
// Godot enum → fastnoise-lite.js string enum mapping (Godot 4.x):
//   noise_type 0 = SIMPLEX        → 'OpenSimplex2'
//   noise_type 1 = SIMPLEX_SMOOTH → 'OpenSimplex2S'
//   noise_type 2 = CELLULAR       → 'Cellular'
//   noise_type 3 = PERLIN         → 'Perlin'
//   noise_type 4 = VALUE_CUBIC    → 'ValueCubic'
//   noise_type 5 = VALUE          → 'Value'
//   fractal_type 0 = NONE         → 'None'
//   fractal_type 1 = FBM          → 'FBm'    (Godot's default)
//   fractal_type 2 = RIDGED       → 'Ridged'
//   fractal_type 3 = PING_PONG    → 'PingPong'

import FastNoiseLite from 'fastnoise-lite';
import {
    DataTexture, LinearMipmapLinearFilter, LinearFilter,
    RepeatWrapping, RGBAFormat, UnsignedByteType,
} from 'three';

export type GodotNoiseType =
    'OpenSimplex2' | 'OpenSimplex2S' | 'Cellular'
    | 'Perlin' | 'ValueCubic' | 'Value';
export type GodotFractalType =
    'None' | 'FBm' | 'Ridged' | 'PingPong';

export interface GodotNoiseConfig {
    /** Output texture size in pixels (square). */
    size?: number;
    /** Mirror of Godot's FastNoiseLite.noise_type. */
    noiseType: GodotNoiseType;
    /** Mirror of Godot's FastNoiseLite.fractal_type. Default FBm (Godot default). */
    fractalType?: GodotFractalType;
    /** Mirror of Godot's FastNoiseLite.seed. */
    seed?: number;
    /** Mirror of Godot's FastNoiseLite.frequency (Godot default 0.01). */
    frequency?: number;
    /** Octaves (Godot default 5). */
    octaves?: number;
    /** Lacunarity (Godot default 2.0). */
    lacunarity?: number;
    /** Gain (Godot default 0.5). */
    gain?: number;
    /** Weighted strength (Godot default 0.0). */
    weightedStrength?: number;
    /** Mirror of Godot's NoiseTexture2D.bump_strength (Godot default 8.0). */
    bumpStrength?: number;
    /** Mirror of Godot's NoiseTexture2D.seamless_blend_skirt (Godot default 0.1). */
    seamlessBlendSkirt?: number;
}

/**
 * Build a seamless tangent-space normal map matching Godot's
 * NoiseTexture2D + FastNoiseLite output. Returns a `DataTexture`
 * configured with `RepeatWrapping` and mipmap generation.
 */
export function makeGodotNoiseNormal(opts: GodotNoiseConfig): DataTexture {
    const size = opts.size ?? 256;
    const bumpStrength = opts.bumpStrength ?? 8.0;
    const blendSkirt = Math.max(1, Math.floor(size * (opts.seamlessBlendSkirt ?? 0.1)));

    // --- Configure FastNoiseLite to match the Godot uniform exactly.
    const noise = new FastNoiseLite(opts.seed ?? 0);
    noise.SetNoiseType(FastNoiseLite.NoiseType[opts.noiseType]);
    noise.SetFractalType(FastNoiseLite.FractalType[opts.fractalType ?? 'FBm']);
    noise.SetFrequency(opts.frequency ?? 0.01);
    noise.SetFractalOctaves(opts.octaves ?? 5);
    noise.SetFractalLacunarity(opts.lacunarity ?? 2.0);
    noise.SetFractalGain(opts.gain ?? 0.5);
    noise.SetFractalWeightedStrength(opts.weightedStrength ?? 0.0);

    // --- Godot's seamless algorithm (modules/noise/noise.h):
    //   1. Generate noise into a (size + skirt) × (size + skirt) source.
    //   2. Quadrant-swap into the output: output(x, y) = source(x + half,
    //      y + half) modulo size. This moves the discontinuity in the
    //      noise from the OUTPUT edges (where tiling shows seams) to the
    //      MIDDLE of the output — output edges then read from adjacent
    //      source pixels and are continuous → seamless tiling.
    //   3. The discontinuity at the output's middle (where source[size-1]
    //      meets source[0]) is bridged by alpha-blending the skirt region
    //      across the middle seam with a smoothstep envelope.
    //
    // The naive "blend the output's left edge toward the right" approach
    // is NOT seamless (output(0, y) ≠ output(size - 1, y) for arbitrary
    // noise). The quadrant swap is what actually makes it tile.
    const total = size + blendSkirt;
    const half = size >> 1;
    const skirtEdge = half + blendSkirt;
    const src = new Float32Array(total * total);
    for (let y = 0; y < total; y++) {
        for (let x = 0; x < total; x++) {
            src[y * total + x] = noise.GetNoise(x, y);
        }
    }

    // Helpers mirroring Godot's img_buff modulo modes. `width = total`
    // (the full source incl. skirt), `alt_width = size` (just the inner
    // region), offset = half. ALT_XY clips to size on both axes (no
    // skirt); ALT_X clips X to size but lets Y reach into the skirt;
    // ALT_Y clips Y to size but lets X into the skirt; DEFAULT uses
    // total on both (full source incl. skirt).
    const mod = (a: number, n: number) => ((a % n) + n) % n;
    const rdAltXY  = (x: number, y: number) =>
        src[mod(y + half, size)  * total + mod(x + half, size)];
    const rdAltX   = (x: number, y: number) =>
        src[mod(y + half, total) * total + mod(x + half, size)];
    const rdAltY   = (x: number, y: number) =>
        src[mod(y + half, size)  * total + mod(x + half, total)];
    const rdDefault = (x: number, y: number) =>
        src[mod(y + half, total) * total + mod(x + half, total)];
    const writeAt = (heights: Float32Array, x: number, y: number, v: number) => {
        heights[mod(y, size) * size + mod(x, size)] = v;
    };
    const readAt = (heights: Float32Array, x: number, y: number) =>
        heights[mod(y, size) * size + mod(x, size)];
    const smoothstep = (e0: number, e1: number, x: number) => {
        const t = Math.max(0, Math.min(1, (x - e0) / (e1 - e0)));
        return t * t * (3 - 2 * t);
    };

    const heights = new Float32Array(size * size);

    // Step 1: quadrant swap.
    for (let y = 0; y < size; y++) {
        for (let x = 0; x < size; x++) {
            heights[y * size + x] = rdAltXY(x, y);
        }
    }

    // Step 2: blend the vertical middle seam using ALT_Y reads (which
    // reach into the right-side skirt for continuation noise). Skip the
    // central square (handled in step 4 with both-axis blending).
    for (let x = half; x < skirtEdge; x++) {
        const alpha = 1 - smoothstep(0.1, 0.9, (x - half) / blendSkirt);
        for (let y = 0; y < size; y++) {
            if (y >= half && y < skirtEdge) continue;
            const dst = readAt(heights, x, y);
            const skirtSample = rdAltY(x, y);
            writeAt(heights, x, y, dst * (1 - alpha) + skirtSample * alpha);
        }
    }

    // Step 3: blend the horizontal middle seam using ALT_X reads.
    for (let y = half; y < skirtEdge; y++) {
        const alpha = 1 - smoothstep(0.1, 0.9, (y - half) / blendSkirt);
        for (let x = 0; x < size; x++) {
            if (x >= half && x < skirtEdge) continue;
            const dst = readAt(heights, x, y);
            const skirtSample = rdAltX(x, y);
            writeAt(heights, x, y, dst * (1 - alpha) + skirtSample * alpha);
        }
    }

    // Step 4: center square — blends both X and Y skirts together.
    for (let y = half; y < skirtEdge; y++) {
        for (let x = half; x < skirtEdge; x++) {
            const xpos = 1 - smoothstep(0.1, 0.9, (x - half) / blendSkirt);
            const ypos = 1 - smoothstep(0.1, 0.9, (y - half) / blendSkirt);
            const topBlend    = rdAltX(x, y)  * (1 - xpos) + rdDefault(x, y) * xpos;
            const bottomBlend = rdAltXY(x, y) * (1 - xpos) + rdAltY(x, y)   * xpos;
            writeAt(heights, x, y, bottomBlend * (1 - ypos) + topBlend * ypos);
        }
    }

    // --- Godot's Image::bump_map_to_normal_map. For each pixel:
    //       n.x = -(h(x+1, y) - h(x-1, y)) * bump * 0.5
    //       n.y = -(h(x, y+1) - h(x, y-1)) * bump * 0.5
    //       n.z = 1
    //       normalize, encode `n * 0.5 + 0.5` into rgb.
    const data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) {
        const yP = (y + 1) % size;
        const yN = (y - 1 + size) % size;
        for (let x = 0; x < size; x++) {
            const xP = (x + 1) % size;
            const xN = (x - 1 + size) % size;
            const hx = heights[y * size + xP] - heights[y * size + xN];
            const hy = heights[yP * size + x] - heights[yN * size + x];
            let nx = -hx * bumpStrength * 0.5;
            let ny = -hy * bumpStrength * 0.5;
            let nz = 1.0;
            const len = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
            nx /= len; ny /= len; nz /= len;
            const i = (y * size + x) * 4;
            data[i + 0] = Math.round((nx * 0.5 + 0.5) * 255);
            data[i + 1] = Math.round((ny * 0.5 + 0.5) * 255);
            data[i + 2] = Math.round((nz * 0.5 + 0.5) * 255);
            data[i + 3] = 255;
        }
    }

    const tex = new DataTexture(data, size, size, RGBAFormat, UnsignedByteType);
    tex.wrapS = RepeatWrapping;
    tex.wrapT = RepeatWrapping;
    tex.magFilter = LinearFilter;
    tex.minFilter = LinearMipmapLinearFilter;
    tex.generateMipmaps = true;
    tex.needsUpdate = true;
    return tex;
}
