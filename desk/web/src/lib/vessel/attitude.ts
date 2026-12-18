// The craft of the attitude widget (the Stats pane: BoatModel <- BoatScene <- StatsPanel), from the
// vessel of `/fcs/scene` (live desk design 7.8), not a fixed model file. The widget has its own
// WebGL canvas: it gets its own meshes and plain materials; the geometry is the vessel's (shared,
// the vessel disposes it).
//
// - What it draws: `attitudeMeshes` (the display meshes if the scene has one, else every vessel
//   mesh), each at its place at rest.
// - Axes: as the widget drew `minipoc.glb` of fcs-webgui: bow to three +z, starboard to −x, up to
//   +y. That is body FSD (x, y, z) → three (−y, −z, x), so the widget's own turns (−pitch about x,
//   +roll about z) stay as they were.
// - Size: the craft centred on its box and scaled so that its largest side is 4 m: the old
//   widget drew the 2 m `minipoc.glb` at the scale 2 (BoatModel.svelte of fcs-webgui bd78d3b).

import { Box3, Group, Matrix4, Mesh, MeshStandardMaterial, Vector3 } from 'three';
import { attitudeMeshes, FOIL_COLOUR, type VesselModel } from './scene';

/** The colour of a display mesh in the widget: HULL_COLOUR of the URDF path of fcs-webgui
 *  (description.ts, the STL hull's paint). */
export const HULL_COLOUR = '#22314f';
/** The largest side of the craft in the widget, m (module comment). */
const WIDGET_SIZE_M = 4;

/** Body FSD → the widget's frame (module comment). Matrix4.set is row-major. */
const FSD_TO_WIDGET = new Matrix4().set(
    0, -1, 0, 0,
    0, 0, -1, 0,
    1, 0, 0, 0,
    0, 0, 0, 1,
);

export interface AttitudeModel { group: Group; dispose(): void }

export function attitudeModel(vessel: VesselModel): AttitudeModel {
    const meshes = attitudeMeshes(vessel);
    const box = new Box3();
    const part = new Box3();
    for (const m of meshes) {
        if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
        box.union(part.copy(m.geometry.boundingBox!).applyMatrix4(m.matrix));
    }
    const size = box.isEmpty() ? 0 : Math.max(...box.getSize(new Vector3()).toArray());
    const scale = size > 0 ? WIDGET_SIZE_M / size : 1;
    const centre = box.isEmpty() ? new Vector3() : box.getCenter(new Vector3());
    // FSD_TO_WIDGET · scale · (p − centre), then each mesh's own rest matrix.
    const place = new Matrix4().makeTranslation(-centre.x, -centre.y, -centre.z)
        .premultiply(new Matrix4().makeScale(scale, scale, scale))
        .premultiply(FSD_TO_WIDGET);
    const group = new Group();
    const materials = new Map<string, MeshStandardMaterial>();
    for (const m of meshes) {
        const colour = m.part === 'hull' ? HULL_COLOUR : FOIL_COLOUR;
        let material = materials.get(colour);
        if (!material) materials.set(colour, (material = new MeshStandardMaterial({ color: colour })));
        const mesh = new Mesh(m.geometry, material);
        mesh.matrixAutoUpdate = false;
        mesh.matrix.multiplyMatrices(place, m.matrix);
        group.add(mesh);
    }
    return { group, dispose: () => materials.forEach((m) => m.dispose()) };
}
