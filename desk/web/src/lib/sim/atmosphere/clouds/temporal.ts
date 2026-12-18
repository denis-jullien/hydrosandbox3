// Quarter-resolution temporal upscale (takram bayer.ts / cloudsResolve.frag): each frame the
// clouds are marched for one full-res pixel of every 4×4 block, in Bayer order over 16 frames.

/** BAYER_INDICES[y * 4 + x] = the frame (mod 16) at which sub-pixel (x, y) is marched. */
export const BAYER_INDICES: readonly number[] = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];

/** The 4×4 sub-pixel (x, y; y down) marched at this frame. */
export function bayerSubpixel(frame: number): [number, number] {
    const i = BAYER_INDICES.indexOf(((frame % 16) + 16) % 16);
    return [i % 4, Math.floor(i / 4)];
}

/** The marched sub-pixel's centre within its 4×4 block, in [0, 1]². */
export function bayerJitter(frame: number): [number, number] {
    const [x, y] = bayerSubpixel(frame);
    return [(x + 0.5) / 4, (y + 0.5) / 4];
}

/** The frame counter the shaders see, wrapped (a multiple of 16 keeps the Bayer order): float32
 *  loses the jitter's fraction after a few hours of frames. */
export const jitterFrame = (frame: number): number => frame % 1024;

/** The resolve's step from the reprojected history towards its variance-clipped value, by how far out
 *  of the clip box it lies (ma: 1 at the box, 2 at twice its half-extent): a quarter at the box (the
 *  box itself jitters with the marched sub-pixel, most where a cloud meets the terrain: snapping made
 *  those pixels flicker), all of it from 2.5 on (a real change, no ghosting). */
export const HISTORY_BLEND_MIN = 0.25;
export const historyBlend = (ma: number, min = HISTORY_BLEND_MIN): number => Math.min(1, Math.max(min, min + 0.5 * (ma - 1)));

/** The weight of the pixel marched this frame's new sample against its (reprojected, clipped)
 *  history: the march starts at a per-frame offset that hides its steps' banding and must average out
 *  over frames; taken outright, it showed as flicker on thin clouds (against the terrain). */
export const MARCHED_WEIGHT = 0.5;
export const marchedPixel = (history: number, sample: number, hasHistory: boolean): number =>
    hasHistory ? history + (sample - history) * MARCHED_WEIGHT : sample;
