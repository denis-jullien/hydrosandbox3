// Specular anti-aliasing for the water (spec 2026-09-27-scene-polish-design.md): where the normal
// changes within a pixel (distant ripples, the 2 cm wake), its variance widens the highlight — the
// filtered GGX roughness of Kaplanyan & Hoffman 2016: α² += min(SAA_K · (|∂n/∂x|² + |∂n/∂y|²),
// SAA_MAX), α = roughness². The water shader (Water.svelte) mirrors this with dFdx / dFdy.
export const SAA_K = 0.25;
export const SAA_MAX = 0.18;

/** The roughness after the specular AA, from the normal's squared screen derivatives. */
export function specularAARoughness(r: number, dx2: number, dy2: number): number {
    return Math.min(1, (r ** 4 + Math.min(SAA_K * (dx2 + dy2), SAA_MAX)) ** 0.25);
}
