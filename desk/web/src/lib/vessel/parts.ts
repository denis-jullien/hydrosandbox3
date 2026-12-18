// The vessel's parts as its URDF states them (fcs-sandbox2 description), not guessed from sizes: a
// mesh with the sim's lifting-line sidecar (the per-vertex `panel` attribute description.ts sets) is
// a lifting surface — a wing, a flap, a mast —; the hull is the sidecar-less visual of the body link,
// the one nearest the root (base_link_fsd: the hull link's STL, or a glb hull's one mesh per
// material); a sidecar-less visual on a link hung under it — a propulsion pod at the foil — is another
// body: drawn, not hull (taken for hull, a pod 0.8 m down made the hull always wet and put the spray's
// source inside it). Only meshes inside a URDF <visual> are the vessel: the viewer's overlays hung
// under the links (range cones, force arrows) are not.
import type { Mesh, Object3D } from 'three';

export interface VesselParts { hull: Mesh[]; surfaces: Mesh[]; bodies: Mesh[] }

function inVisual(o: Object3D, root: Object3D): boolean {
    for (let n = o.parent; n && n !== root; n = n.parent) if ((n as { isURDFVisual?: boolean }).isURDFVisual) return true;
    return false;
}

/** URDF links between a mesh and the root (the body link has the fewest). */
function linkDepth(o: Object3D, root: Object3D): number {
    let depth = 0;
    for (let n = o.parent; n && n !== root; n = n.parent) if ((n as { isURDFLink?: boolean }).isURDFLink) depth++;
    return depth;
}

/** The hull meshes, the lifting surfaces and the other bodies, each in traversal order. */
export function vesselParts(root: Object3D): VesselParts {
    const surfaces: Mesh[] = [];
    const plain: { mesh: Mesh; depth: number }[] = [];
    root.traverse((o) => {
        const m = o as Mesh;
        if (!m.isMesh || !inVisual(m, root)) return;
        if (m.geometry.getAttribute('panel')) surfaces.push(m);
        else plain.push({ mesh: m, depth: linkDepth(m, root) });
    });
    const body = Math.min(...plain.map((p) => p.depth));
    return {
        hull: plain.filter((p) => p.depth === body).map((p) => p.mesh),
        surfaces,
        bodies: plain.filter((p) => p.depth !== body).map((p) => p.mesh),
    };
}
