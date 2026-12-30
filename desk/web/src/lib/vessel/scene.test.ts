// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { Box3, BoxGeometry, BufferGeometry, Color, Group, Mesh, MeshStandardMaterial, Vector3 } from 'three';
import { MeshPhysicalNodeMaterial } from 'three/webgpu';
import { GLTFExporter } from 'three/examples/jsm/exporters/GLTFExporter.js';
import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MessageReader } from '@foxglove/rosmsg2-serialization';
import { VESSEL_LAYER } from '$lib/sim/layers';
import {
    attitudeMeshes, bodyFrame, buildVessel, createVesselScene, FLAP_COLOUR, FOIL_COLOUR, SCENE_TOPIC,
    type CraftSceneMsg, type SceneDisplayMsg, type SceneMeshMsg, type VesselSceneState,
} from './scene';

// The store's collaborator: `watchTopics` hands each handler to the test (the last one is the
// store that the test made).
const ros = vi.hoisted(() => ({
    handlers: [] as { match: (topic: string) => boolean; on: (topic: string, message: unknown) => void }[],
}));
vi.mock('$lib/ros/topics', () => ({
    watchTopics: (match: (topic: string) => boolean, on: (topic: string, message: unknown) => void) => {
        const entry = { match, on };
        ros.handlers.push(entry);
        return () => { ros.handlers = ros.handlers.filter((h) => h !== entry); };
    },
}));
vi.mock('$lib/stores/ros-connection', () => ({
    rosConnection: { fetchAsset: (uri: string) => Promise.reject(new Error(`${uri}: no bridge`)) },
}));

const frame = (name: string, kind: string, signal = '', parent = name === 'body' ? '' : 'body') => ({
    name, parent, kind, pivot: [0, 0, 0], axis: [0, 0, 0], lower_rad: 0, upper_rad: 0, signal,
});

/** A unit square at z = 0.5 (two triangles) on `frameName`, with the strips and rings given. */
const square = (frameName: string, kind = 'foil', strip = [3, 4], ring = [7, 8]): SceneMeshMsg => ({
    part: 'wing', kind, frame: frameName,
    points: new Float32Array([0, 0, 0.5, 1, 0, 0.5, 1, 1, 0.5, 0, 1, 0.5]),
    triangles: new Uint32Array([0, 1, 2, 0, 2, 3]),
    strip: new Int32Array(strip), ring: new Int32Array(ring),
});

function scene(over: Partial<CraftSceneMsg> = {}): CraftSceneMsg {
    return {
        stamp: { sec: 0, nanosec: 0 }, craft_file: '/c/t.py', craft_name: 't',
        shape_id: 'a'.repeat(16), mechanism_id: 'b'.repeat(16), mesh_id: 'c'.repeat(16),
        frames: [frame('body', 'body'), frame('rake', 'joint', 'rake'), frame('wing.flaps[0]', 'surface', 'flap_port')],
        meshes: [square('body'), square('wing.flaps[0]', 'foil', [5, -1], [9, -1]), square('rake', 'pod', [-1, -1], [-1, -1])],
        lattice: { ring_corners: new Float32Array(), ring_strip: new Int32Array(), ring_part: new Int32Array(), part_names: [], part_frames: [], strip_points: new Float32Array(), strip_ends: new Float32Array() },
        controls: [], radars: [], propellers: [], displays: [],
        ...over,
    };
}

const refuse = (uri: string) => Promise.reject(new Error(`${uri}: refused`));
const meshesOf = (o: { traverse(f: (o: unknown) => void): void }) => {
    const out: Mesh[] = [];
    o.traverse((x) => { if ((x as Mesh).isMesh) out.push(x as Mesh); });
    return out;
};

describe('buildVessel', () => {
    it('buildVessel makes one link per frame and per surface', async () => {
        const v = await buildVessel(scene(), refuse);
        expect(Object.keys(v.links)).toEqual(['body', 'rake', 'wing.flaps[0]']);
        // Each /tf hs/<name> is the whole pose from base_link_fsd: the links are siblings below
        // the root, at the identity until a transform comes.
        for (const link of Object.values(v.links)) {
            expect(link.parent).toBe(v.root);
            expect(link.position.length()).toBe(0);
            expect(link.quaternion.angleTo(link.quaternion.clone().identity())).toBe(0);
        }
        // The root turns body FSD into the vessel group's frame (coord.ts): forward → −z, down → −y.
        v.root.updateMatrixWorld(true);
        const at = (x: number, y: number, z: number) => new Vector3(x, y, z).applyMatrix4(v.links.body.matrixWorld);
        expect(at(1, 0, 0).distanceTo(new Vector3(0, 0, -1))).toBeLessThan(1e-9);
        expect(at(0, 1, 0).distanceTo(new Vector3(1, 0, 0))).toBeLessThan(1e-9);
        expect(at(0, 0, 1).distanceTo(new Vector3(0, -1, 0))).toBeLessThan(1e-9);
        expect(v.scene.shape_id).toBe('a'.repeat(16));
        expect(bodyFrame(v)).toBe('body');
    });

    it('a surface mesh hangs below its surface link', async () => {
        const v = await buildVessel(scene(), refuse);
        const [flap] = meshesOf(v.links['wing.flaps[0]']);
        expect(flap.parent).toBe(v.links['wing.flaps[0]']);
        // The points stay in body FSD: the link carries the whole pose.
        expect(Array.from(flap.geometry.getAttribute('position').array.slice(0, 3))).toEqual([0, 0, 0.5]);
        const painted = Object.fromEntries(v.painted.map((p) => [p.mesh.parent!.name, p]));
        expect(Object.keys(painted).sort()).toEqual(['body', 'wing.flaps[0]']);   // the pod is not painted
        expect(painted['wing.flaps[0]']).toMatchObject({ joint: 'flap_port', flap: true, maxPanel: 5, maxRing: 9 });
        expect(painted.body).toMatchObject({ joint: '', flap: false, maxPanel: 4, maxRing: 8 });
        expect((painted['wing.flaps[0]'].mesh.material as MeshPhysicalNodeMaterial).color.getHexString()).toBe(FLAP_COLOUR.slice(1));
        expect((painted.body.mesh.material as MeshPhysicalNodeMaterial).color.getHexString()).toBe(FOIL_COLOUR.slice(1));
        for (const m of meshesOf(v.root)) expect(m.layers.isEnabled(VESSEL_LAYER)).toBe(true);
        expect(meshesOf(v.links.rake)[0].userData.vesselPart).toBe('body');
        expect(flap.userData.vesselPart).toBe('surface');
    });

    it('each triangle vertex carries the strip and ring of its triangle', async () => {
        const v = await buildVessel(scene(), refuse);
        const [wing] = meshesOf(v.links.body);
        const g = wing.geometry;
        expect(g.index).toBeNull();                                      // three vertices per triangle
        expect(g.getAttribute('position').count).toBe(6);
        expect(Array.from(g.getAttribute('strip').array)).toEqual([3, 3, 3, 4, 4, 4]);
        expect(Array.from(g.getAttribute('ring').array)).toEqual([7, 7, 7, 8, 8, 8]);
        // the second triangle is a c d of the quad
        expect(Array.from(g.getAttribute('position').array.slice(9, 18))).toEqual([0, 0, 0.5, 1, 1, 0.5, 0, 1, 0.5]);
        expect(g.getAttribute('normal')).toBeDefined();
    });

    it('gives the bounds of the craft at rest in body FSD', async () => {
        const v = await buildVessel(scene({ meshes: [square('body'), { ...square('rake', 'pod'), points: new Float32Array([-1, 0, 2, 0, -1, 2, 0, 0, 2, 0, 0, 2]) }] }), refuse);
        expect(v.bounds.min.toArray()).toEqual([-1, -1, 0.5]);
        expect(v.bounds.max.toArray()).toEqual([1, 1, 2]);
    });

    it('a display mesh loads through fetchAsset with its matrix', async () => {
        // A glb as hull.glb: one node turned +90° about x (y up to the file's z up); its box is
        // 2 (x) by 1 (y) by 0.5 (z) in the node, so 2 by 0.5 by 1 in the scene of the file.
        const node = new Mesh(new BoxGeometry(2, 1, 0.5), new MeshStandardMaterial({ color: '#c01010', metalness: 0.5, roughness: 0.25 }));
        node.position.set(1, 0, 0);
        node.rotation.x = Math.PI / 2;
        const file = new Group();
        file.add(node);
        const glb = new Uint8Array(await new GLTFExporter().parseAsync(file, { binary: true }) as ArrayBuffer);
        const display: SceneDisplayMsg = {
            uri: 'file:///c/hull.glb', frame: 'body',
            // row-major: file (x fwd, y port, z up) → body FSD (x, −y, −z), then 0.5 m forward
            matrix: new Float64Array([1, 0, 0, 0.5, 0, -1, 0, 0, 0, 0, -1, 0.25, 0, 0, 0, 1]),
        };
        const asked: string[] = [];
        const v = await buildVessel(scene({ meshes: [], displays: [display] }),
            (uri) => { asked.push(uri); return Promise.resolve(glb); });
        expect(asked).toEqual(['file:///c/hull.glb']);
        const [hull] = meshesOf(v.links.body);
        expect(hull.userData.vesselPart).toBe('hull');
        const material = hull.material as MeshPhysicalNodeMaterial;
        expect(material.isNodeMaterial).toBe(true);
        expect(material.color.getHexString()).toBe(new Color('#c01010').getHexString());
        expect(hull.layers.isEnabled(VESSEL_LAYER)).toBe(true);
        // In body FSD: x 0 to 2 then + 0.5; y −0.25 to 0.25; file z −0.5 to 0.5 → −z, + 0.25.
        expect(v.bounds.min.toArray().map((c) => +c.toFixed(9))).toEqual([0.5, -0.25, -0.25]);
        expect(v.bounds.max.toArray().map((c) => +c.toFixed(9))).toEqual([2.5, 0.25, 0.75]);
        expect(attitudeMeshes(v).map((m) => m.part)).toEqual(['hull']);
    });

    it('draws a fixed disc for each propeller at its centre, across its axis, of its radius', async () => {
        const v = await buildVessel(scene({
            meshes: [], propellers: [{ name: 'shaft', frame: 'rake', centre: [-0.5, 0, 0.8], axis: [1, 0, 0], radius_m: 0.1 }],
        }), refuse);
        const [disc] = meshesOf(v.links.rake);
        expect(disc.name).toBe('shaft');
        expect(disc.userData.vesselPart).toBe('body');
        expect(v.painted).toEqual([]);
        // the disc in the plane x = −0.5 (float32 points: 6 digits)
        expect(v.bounds.min.toArray().map((c) => +c.toFixed(6))).toEqual([-0.5, -0.1, 0.7]);
        expect(v.bounds.max.toArray().map((c) => +c.toFixed(6))).toEqual([-0.5, 0.1, 0.9]);
    });

    it('fails with the name of a frame that the scene does not have', async () => {
        await expect(buildVessel(scene({ meshes: [square('nowhere')] }), refuse)).rejects.toThrow(/nowhere/);
    });

    it('a refused display mesh gives a vessel with every link and one warning', async () => {
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        const display = { uri: 'file:///c/hull.glb', frame: 'body', matrix: new Float64Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]) };
        const v = await buildVessel(scene({ displays: [display] }), refuse);
        expect(Object.keys(v.links)).toEqual(['body', 'rake', 'wing.flaps[0]']);
        expect(v.warnings).toEqual(['Display mesh not loaded: hull.glb: refused']);
        expect(meshesOf(v.root).some((m) => m.userData.vesselPart === 'hull')).toBe(false);
        expect(attitudeMeshes(v).map((m) => m.part)).toEqual(['surface', 'body', 'surface']);   // the vessel meshes
        vi.restoreAllMocks();
    });

    it('the attitude widget draws the vessel meshes when there is no display mesh', async () => {
        const v = await buildVessel(scene(), refuse);
        const drawn = attitudeMeshes(v);
        expect(drawn.map((m) => m.part)).toEqual(['surface', 'body', 'surface']);   // by link: body, rake, flap
        // at rest, in body FSD, whatever pose the links have now
        v.links['wing.flaps[0]'].position.set(5, 5, 5);
        expect(new Box3().setFromBufferAttribute(drawn[2].geometry.getAttribute('position') as never)
            .applyMatrix4(drawn[2].matrix).min.toArray()).toEqual([0, 0, 0.5]);
    });
});

describe('the bridge message', () => {
    it('the CraftScene of the bridge decodes and builds (nested messages, fixed and open arrays)', async () => {
        // Schema text and CDR bytes as foxglove_bridge 3.6 sent them for a CraftScene of rclpy
        // (fixtures/craft_scene.bridge.json); decoded as watchTopics decodes each channel.
        const fixture = JSON.parse(readFileSync('src/lib/vessel/fixtures/craft_scene.bridge.json', 'utf8'));
        expect(fixture.channel.topic).toBe(SCENE_TOPIC);
        const reader = new MessageReader(parseMessageDefinition(fixture.channel.schema, { ros2: true }));
        const bytes = Uint8Array.from(atob(fixture.payload_base64), (c) => c.charCodeAt(0));
        const m = reader.readMessage(bytes) as CraftSceneMsg;
        expect([m.stamp.sec, m.stamp.nanosec, m.shape_id, m.mesh_id]).toEqual([12, 345, '0123456789abcdef', '00ff00ff00ff00ff']);
        expect(m.frames.map((f) => [f.name, f.kind, f.signal])).toEqual([['body', 'body', ''], ['wing.flaps[0]', 'surface', 'flap_port']]);
        expect(Array.from(m.frames[1].pivot)).toEqual([0.1, 0.2, 0.3]);
        expect(Array.from(m.meshes[0].triangles)).toEqual([0, 1, 2, 0, 2, 3]);
        expect(Array.from(m.meshes[0].strip)).toEqual([4, -1]);
        expect(Array.from(m.meshes[1].points)).toEqual(Array.from(new Float32Array([0, 0, 0.6, -0.2, 0, 0.6, -0.2, 0.3, 0.6])));
        expect(Array.from(m.lattice.ring_corners)).toHaveLength(12);
        expect(m.lattice.part_names).toEqual(['wing']);
        expect(m.controls).toEqual([{ control: 'flap', thing: 'flap_port', kind: 'angle_rad' }]);
        expect(m.radars[0].name).toBe('a121_left');
        expect(m.propellers[0].radius_m).toBe(0.1);
        expect(Array.from(m.displays[0].matrix)).toEqual([1, 0, 0, 0.5, 0, -1, 0, 0, 0, 0, -1, 0.25, 0, 0, 0, 1]);
        const v = await buildVessel({ ...m, displays: [] }, refuse);
        expect(Object.keys(v.links)).toEqual(['body', 'wing.flaps[0]']);
        expect(Array.from(meshesOf(v.links.body)[0].geometry.getAttribute('strip').array)).toEqual([4, 4, 4, -1, -1, -1]);
    });
});

describe('vesselScene', () => {
    let state: VesselSceneState;
    let stop: (() => void) | null = null;
    const settle = () => new Promise((resolve) => setTimeout(resolve, 20));
    const deliver = (m: CraftSceneMsg) => {
        const h = ros.handlers[ros.handlers.length - 1];
        expect(h.match(SCENE_TOPIC)).toBe(true);
        h.on(SCENE_TOPIC, m);
    };

    afterEach(() => {
        stop?.();
        stop = null;
        vi.restoreAllMocks();
    });

    it('the vessel builds when the scene comes after the connection', async () => {
        const store = createVesselScene(refuse);
        stop = store.subscribe((s) => { state = s; });
        expect(state).toEqual({ vessel: null, error: null, building: false });   // "Waiting for /fcs/scene…"
        await settle();
        expect(state.vessel).toBeNull();
        deliver(scene());
        expect(state.building).toBe(true);
        await vi.waitFor(() => expect(state.vessel).not.toBeNull());
        expect(state).toMatchObject({ error: null, building: false });
        expect(get(store).vessel!.scene.craft_name).toBe('t');
    });

    it('a new scene with another shape id replaces the vessel', async () => {
        const store = createVesselScene(refuse);
        stop = store.subscribe((s) => { state = s; });
        deliver(scene());
        await vi.waitFor(() => expect(state.vessel).not.toBeNull());
        const first = state.vessel!;
        const disposed = vi.spyOn(BufferGeometry.prototype, 'dispose');
        deliver(scene({ craft_name: 'again' }));                 // the same ids: a re-delivery
        await settle();
        expect(state.vessel).toBe(first);
        expect(state.building).toBe(false);
        deliver(scene({ shape_id: 'd'.repeat(16), meshes: [square('body')] }));
        await vi.waitFor(() => expect(state.vessel).not.toBe(first));
        expect(state.vessel!.scene.shape_id).toBe('d'.repeat(16));
        expect(disposed).toHaveBeenCalledTimes(3);              // the three meshes of the first vessel
    });

    it('a new scene with another display mesh or placement replaces the vessel (the ids of the core do not cover it)', async () => {
        const glb = new Uint8Array(await new GLTFExporter().parseAsync(new Mesh(new BoxGeometry(1, 1, 1)), { binary: true }) as ArrayBuffer);
        const store = createVesselScene(() => Promise.resolve(glb));
        stop = store.subscribe((s) => { state = s; });
        const at = (x: number) => ({ uri: 'file:///c/hull.glb', frame: 'body', matrix: new Float64Array([1, 0, 0, x, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]) });
        deliver(scene({ displays: [at(0)] }));
        await vi.waitFor(() => expect(state.vessel).not.toBeNull());
        const first = state.vessel!;
        deliver(scene({ displays: [at(0.5)] }));
        await vi.waitFor(() => expect(state.vessel).not.toBe(first));
        expect(state.vessel!.scene.displays[0].matrix[3]).toBe(0.5);
    });

    it('a vessel with a display warning is built again when the same scene comes again (a reconnect)', async () => {
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        const glb = new Uint8Array(await new GLTFExporter().parseAsync(new Mesh(new BoxGeometry(1, 1, 1)), { binary: true }) as ArrayBuffer);
        let served = false;
        const asked: string[] = [];
        const store = createVesselScene((uri) => { asked.push(uri); return served ? Promise.resolve(glb) : refuse(uri); });
        stop = store.subscribe((s) => { state = s; });
        const display = { uri: 'file:///c/hull.glb', frame: 'body', matrix: new Float64Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]) };
        deliver(scene({ displays: [display] }));
        await vi.waitFor(() => expect(state.vessel?.warnings).toHaveLength(1));
        const first = state.vessel!;
        served = true;
        deliver(scene({ displays: [display] }));
        await vi.waitFor(() => expect(state.vessel).not.toBe(first));
        expect(asked).toEqual(['file:///c/hull.glb', 'file:///c/hull.glb']);
        expect(state.vessel!.warnings).toEqual([]);
        deliver(scene({ displays: [display] }));            // no warning now: a re-delivery is ignored
        await settle();
        expect(asked).toHaveLength(2);
    });

    it('keeps the vessel and says why when a new scene fails', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => {});
        const store = createVesselScene(refuse);
        stop = store.subscribe((s) => { state = s; });
        deliver(scene());
        await vi.waitFor(() => expect(state.vessel).not.toBeNull());
        const first = state.vessel!;
        deliver(scene({ shape_id: 'e'.repeat(16), meshes: [square('nowhere')] }));
        await vi.waitFor(() => expect(state.error).toMatch(/nowhere/));
        expect(state.vessel).toBe(first);
        expect(state.building).toBe(false);
    });

    it('keeps its own copy of the arrays of a message (the socket buffer is reused)', async () => {
        const store = createVesselScene(refuse);
        stop = store.subscribe((s) => { state = s; });
        const m = scene();
        deliver(m);
        await vi.waitFor(() => expect(state.vessel).not.toBeNull());
        (m.meshes[0].points as Float32Array).fill(9);
        expect(state.vessel!.scene.meshes[0].points[0]).toBe(0);
    });
});
