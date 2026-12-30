// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { Box3, Mesh, MeshStandardMaterial, Vector3 } from 'three';
import { attitudeModel, HULL_COLOUR } from './attitude';
import { buildVessel, FOIL_COLOUR, type CraftSceneMsg } from './scene';

// A box 2 m long (x 0 to 2), 0.5 m wide (y ±0.25), 0.5 m deep (z 0 to 0.5), body FSD: its two
// faces z = 0 (top) and z = 0.5 (bottom), each two triangles, and a bow point at (2, 0, 0.25).
const points = new Float32Array([0, -0.25, 0, 2, -0.25, 0, 2, 0.25, 0, 0, 0.25, 0, 0, -0.25, 0.5, 2, -0.25, 0.5, 2, 0.25, 0.5, 0, 0.25, 0.5]);
const scene: CraftSceneMsg = {
    stamp: { sec: 0, nanosec: 0 }, craft_file: '/c/t.py', craft_name: 't', shape_id: 'a', mechanism_id: 'b', mesh_id: 'c',
    frames: [{ name: 'body', parent: '', kind: 'body', pivot: [0, 0, 0], axis: [0, 0, 0], lower_rad: 0, upper_rad: 0, signal: '' }],
    meshes: [{ part: 'board', kind: 'foil', frame: 'body', points, triangles: new Uint32Array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7]), strip: new Int32Array(4), ring: new Int32Array(4) }],
    lattice: { ring_corners: [], ring_strip: [], ring_part: [], part_names: [], part_frames: [], strip_points: [], strip_ends: [] },
    controls: [], radars: [], propellers: [], displays: [],
};

describe('attitudeModel', () => {
    it('draws the craft bow to +z, up to +y, centred, its largest side 4 m (the old widget)', async () => {
        const v = await buildVessel(scene, () => Promise.reject(new Error('none')));
        const { group, dispose } = attitudeModel(v);
        group.updateMatrixWorld(true);
        const box = new Box3().setFromObject(group);
        expect(box.min.toArray().map((c) => +c.toFixed(9))).toEqual([-0.5, -0.5, -2]);
        expect(box.max.toArray().map((c) => +c.toFixed(9))).toEqual([0.5, 0.5, 2]);
        const mesh = group.children[0] as Mesh;
        expect(mesh.geometry).toBe((v.links.body.children[0] as Mesh).geometry);   // shared
        // the bow (FSD x = 2) is at +z; the top (FSD z = 0) is at +y; starboard (FSD +y) at −x
        const at = (x: number, y: number, z: number) => new Vector3(x, y, z).applyMatrix4(mesh.matrixWorld);
        expect(at(2, 0, 0.25).z).toBeCloseTo(2, 9);
        expect(at(1, 0, 0).y).toBeCloseTo(0.5, 9);
        expect(at(1, 0.25, 0.25).x).toBeCloseTo(-0.5, 9);
        expect((mesh.material as MeshStandardMaterial).color.getHexString()).toBe(FOIL_COLOUR.slice(1));
        expect(HULL_COLOUR).toBe('#22314f');
        dispose();
    });
});
