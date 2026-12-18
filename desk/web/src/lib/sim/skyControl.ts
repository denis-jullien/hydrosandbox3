// Sun light decisions, kept out of the sky component so they are testable.

/** Resize a light's shadow map for WebGPU: set `mapSize` only — ShadowNode re-sizes its own
 *  target from it every shadow render. Disposing / nulling `shadow.map` (the WebGL idiom) left
 *  ShadowNode reading a null map (`depthTexture` of null) on the next render. */
export function applyShadowMapSize(shadow: { mapSize: { x: number; set(x: number, y: number): unknown } }, size: number): boolean {
    if (shadow.mapSize.x === size) return false;
    shadow.mapSize.set(size, size);
    return true;
}
