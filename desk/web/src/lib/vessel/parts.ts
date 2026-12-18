// The vessel's parts as the scene states them (scene.ts sets `userData.vesselPart` on each vessel
// mesh), not guessed from sizes: a foil or a strut of the core is a lifting surface; a display mesh
// of the craft file (a .glb, for the eye only) is the hull; a pod of the core is another body:
// drawn, not hull (taken for hull, a pod 0.8 m down made the hull always wet and put the spray's
// source inside it). A mesh with no mark is not the vessel: the viewer's overlays hung under the
// links (range cones, force arrows) have none.
import type { Mesh, Object3D } from 'three';

export interface VesselParts { hull: Mesh[]; surfaces: Mesh[]; bodies: Mesh[] }

/** The hull meshes, the lifting surfaces and the other bodies, each in traversal order. */
export function vesselParts(root: Object3D): VesselParts {
    const parts: VesselParts = { hull: [], surfaces: [], bodies: [] };
    root.traverse((o) => {
        const m = o as Mesh;
        if (!m.isMesh) return;
        const part = m.userData.vesselPart;
        if (part === 'hull') parts.hull.push(m);
        else if (part === 'surface') parts.surfaces.push(m);
        else if (part === 'body') parts.bodies.push(m);
    });
    return parts;
}
