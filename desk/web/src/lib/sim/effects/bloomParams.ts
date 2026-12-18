// Bloom on the HDR image (spec 2026-09-27-scene-polish-design.md): the sun and its glints glow
// instead of clipping. The tone mapping applies the exposure after the bloom, so its threshold is
// set in exposed units and divided by the exposure each frame.
export const BLOOM_THRESHOLD = 1.0;
export const BLOOM_STRENGTH = 0.08;
export const BLOOM_RADIUS = 0.35;
/** The bloom's input clamped at this many times white (exposed): the sun's disc and the brightest
 *  glints glow without flooding the frame. */
export const BLOOM_CLAMP = 6;

/** The bloom node's threshold (HDR units) for this frame's exposure. */
export const bloomThreshold = (exposure: number): number => BLOOM_THRESHOLD / Math.max(exposure, 1e-6);

/** The clamp on the bloom's input (HDR units) for this frame's exposure. */
export const bloomClamp = (exposure: number): number => BLOOM_CLAMP / Math.max(exposure, 1e-6);
