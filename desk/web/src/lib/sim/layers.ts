// Render layers the water's planar mirror sees (effects/waterReflection.ts): the streamed terrain's
// tiles and the vessel's meshes; everything else (the water, the spray, the overlays) stays on layer 0.
export const TERRAIN_LAYER = 5;
export const VESSEL_LAYER = 6;
/** See-through overlays (the radar cones): only on this layer, drawn by their own pass after the haze and
 *  the underwater fog (RenderPipeline), never by the scene, the refraction prepass or the mirror. */
export const OVERLAY_LAYER = 7;
