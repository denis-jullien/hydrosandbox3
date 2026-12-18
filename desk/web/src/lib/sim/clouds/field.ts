// The cloud shadow every sun-lit material receives: takram's beer shadow map under its clouds.

import { Fn, If, float, positionWorld } from 'three/tsl';
import type { NodeMaterial } from 'three/webgpu';
import { takramCloudShadow, takramShadow } from './shadowSample';

/** receivedShadowNode for sun-lit materials: the light's shadow × the cloud transmittance above
 *  the fragment while the takram clouds cast shadows (dims direct sun only; environment light is
 *  untouched). */
// Cast: @types/three types receivedShadowNode as `() => Node`, but three calls it with the shadow
// term (see NodeMaterial.receivedShadowNode docs).
export const cloudReceivedShadow = Fn(([shadow]: [any]) => {
    const t = float(1).toVar();
    If(takramShadow.enabled.greaterThan(0.5), () => {
        t.assign(takramCloudShadow(positionWorld));
    });
    return shadow.mul(t);
}) as unknown as NonNullable<NodeMaterial['receivedShadowNode']>;
