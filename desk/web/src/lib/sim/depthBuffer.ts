// The scene's depth buffer: reversed (the near plane at 1, the far plane and the sky at 0) and float —
// three's reversedDepthBuffer. A forward buffer from the camera's 0.1 m near plane resolved the terrain
// km out to tens of metres (15 m at 5 km, 60 m at 10 km): tile edges and skirts took turns in front and
// distant slopes flickered in place; a reversed float buffer keeps ~1e-7 of the distance everywhere.
// Depth readers go through these helpers, which follow the renderer as three's and takram's nodes do.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Fn, viewZToPerspectiveDepth, viewZToReversedPerspectiveDepth } from 'three/tsl';

/** The viewer's renderer option (routes/viewer); CPU code that has no renderer at hand reads it here. */
export const REVERSED_DEPTH = true;

const reversed = (builder: any): boolean => builder.renderer.reversedDepthBuffer === true;

/** A sampled scene depth at the far plane: nothing drawn there (the sky). */
export const isFarDepth = Fn(([d]: [any], builder: any) => (reversed(builder) ? d.lessThanEqual(0) : d.greaterThanEqual(1))) as (d: any) => any;

/** A sampled depth in forward order: 0 at the near plane, 1 at the far one. */
export const forwardDepth = Fn(([d]: [any], builder: any) => (reversed(builder) ? d.oneMinus() : d)) as (d: any) => any;

/** The depth a fragment at view z (negative) writes: a material's depthNode. */
export const perspectiveDepth = Fn(([viewZ, near, far]: [any, any, any], builder: any) =>
    reversed(builder) ? viewZToReversedPerspectiveDepth(viewZ, near, far) : viewZToPerspectiveDepth(viewZ, near, far)) as (viewZ: any, near: any, far: any) => any;

/** A shadow-map depth with the light's bias, as three's ShadowNode applies it (subtracted when reversed). */
export const biasedShadowDepth = Fn(([z, bias]: [any, any], builder: any) => (reversed(builder) ? z.sub(bias) : z.add(bias))) as (z: any, bias: any) => any;
