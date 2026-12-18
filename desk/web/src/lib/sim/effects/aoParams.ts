// Ambient occlusion on the vessel: N8AO (effects/ao/n8ao, vendored) at half resolution with depth-aware
// upsampling, applied where the visible surface is the boat. The mask is exact: a depth-only pass of the
// vessel's layer, compared with the scene's depth — the boat is visible where its own depth is the
// scene's. (The earlier guess — inside the vessel's sphere and 8 cm above the local sea — cut the struts
// and the hull near the water: a seam where the AO stopped.) RenderPipeline mirrors aoMaskFromDepth in TSL.
import type { N8AOConfiguration } from './ao/n8ao/math';

/** The two passes' depths agree to this fraction of the view depth where the boat is visible. */
export const AO_MASK_TOLERANCE = 1e-3;

/** 1 where the visible surface is the boat: the vessel pass saw something (depth < 1) at the scene's
 *  own view depth (anything in front of it — the water over a foil, spray — makes the scene nearer). */
export function aoMaskFromDepth(sceneViewZ: number, vesselViewZ: number, vesselDepth: number): 0 | 1 {
    return vesselDepth < 1 && Math.abs(sceneViewZ - vesselViewZ) <= Math.abs(vesselViewZ) * AO_MASK_TOLERANCE ? 1 : 0;
}

/** The colour darkened by the AO where the mask is 1. */
export const aoApply = (color: number, ao: number, mask: number): number => color * (1 - mask + mask * ao);

/** N8AO's look on the ~2 m boat: its radius in metres (the tunnel, the cabin's joints, the struts' roots),
 *  pow(ao, 5) (N8AO's default; 3 left the creases barely darker than the deck). */
export const AO_RADIUS = 0.4;
export const AO_INTENSITY = 5;

export function applyN8AOSettings(c: N8AOConfiguration): void {
    c.halfRes = true;
    c.depthAwareUpsampling = true;
    c.renderMode = 1;                 // "AO": the factor (the pipeline blends it under the mask)
    c.gammaCorrection = false;        // linear HDR, before the tone mapping
    c.screenSpaceRadius = false;
    c.aoRadius = AO_RADIUS;
    c.distanceFalloff = 1;
    c.intensity = AO_INTENSITY;
    c.aoSamples = 16;
    c.denoiseSamples = 8;
    c.denoiseRadius = 12;
    c.transparencyAware = false;
    c.accumulate = false;
}
