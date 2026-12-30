// The vessel from the HS scene message `/fcs/scene` (`hs_interfaces/CraftScene`, latched; live
// desk design 6.1, 7.1, 7.5). The scene is in body FSD at zero angles, metres.
//
// - The root turns body FSD into the vessel group's frame (FSD_TO_VESSEL, coord.ts). Below it, one
//   link (a Group) for each `SceneFrame`, all siblings: each `/tf` `hs/<name>` is the whole pose
//   from `base_link_fsd`, not the pose relative to the parent frame (tfTracker.ts). A link is at
//   the identity until a transform comes (its rest pose).
// - Each `SceneMesh` is one mesh below the link of its frame, with its points as they are (body
//   FSD). The triangles are made into three vertices each (flat normals, as the STL meshes of
//   the URDF path were), each vertex with the `strip` and `ring` of its triangle (-1: none).
// - A foil or a strut is a lifting surface: it gets the panel paint (paint.ts), with `joint` = the
//   signal of its frame and `flap` = its frame is a moving surface. A pod is another body.
// - Each `SceneDisplay` (a .glb, for the eye only: the hull) comes through `fetchAsset` (the
//   bridge's `assets` capability, its `asset_uri_allowlist`); one that does not load is left out
//   with a line in `VesselModel.warnings` (ruling R-T10). It goes below the link of its frame
//   with the matrix of the message: a point of the glTF scene (with the turns of its own nodes)
//   to body FSD. No other turn: for `hull.glb` the matrix is diag(1, −1, −1, 1)
//   (ros/tests/test_scene_build.py) because its node turns glTF's y up into z up.
// - Each `ScenePropeller` is a fixed disc (parity table: "drawn fixed, as in WG with FS2") below
//   the link of its frame: a circle of its radius at its centre, across its axis, both faces
//   drawn. It is a 'body': no spray, no hull.
// - Each vessel mesh has `userData.vesselPart` ('surface', 'body' or 'hull'): the overlays hung
//   below the links later (arrows, cones) have none, so vesselParts (parts.ts) does not see them.
//
// The store `vesselScene` builds the vessel of each delivered scene. A scene with the key of the
// current vessel (a reconnect's re-delivery) is ignored, unless the vessel has warnings (its
// display meshes are fetched again); another one replaces the vessel. The key is the ids (shape,
// mechanism, mesh) and the display meshes and propellers: the ids of the core do not cover those
// two, and a changed hull file or placement must show. A failed build keeps the previous vessel
// and says why. The watch starts when this module loads, so the one latched delivery of a shared
// subscription is not missed.

import { readable, type Readable } from 'svelte/store';
import {
    Box3, BufferAttribute, BufferGeometry, CircleGeometry, DoubleSide, Group, Matrix4, Mesh,
    Quaternion, Vector3, type Material, type MeshStandardMaterial, type Object3D,
} from 'three';
import { MeshPhysicalNodeMaterial } from 'three/webgpu';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { VESSEL_LAYER } from '$lib/sim/layers';
import { FSD_TO_VESSEL } from '$lib/sim/coord';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';

export const SCENE_TOPIC = '/fcs/scene';
export const FOIL_COLOUR = '#1f2937';
export const FLAP_COLOUR = '#ea580c';

type Numbers = ArrayLike<number>;

export interface SceneFrameMsg {
    name: string; parent: string; kind: string; pivot: Numbers; axis: Numbers;
    lower_rad: number; upper_rad: number; signal: string;
}
export interface SceneMeshMsg {
    part: string; kind: string; frame: string;
    points: Numbers; triangles: Numbers; strip: Numbers; ring: Numbers;
}
export interface SceneDisplayMsg { uri: string; frame: string; matrix: Numbers }
export interface SceneLatticeMsg {
    ring_corners: Numbers; ring_strip: Numbers; ring_part: Numbers; part_names: string[]; part_frames: string[];
    strip_points: Numbers; strip_ends: Numbers;
}
export interface CraftSceneMsg {
    stamp: { sec: number; nanosec: number };
    craft_file: string; craft_name: string; shape_id: string; mechanism_id: string; mesh_id: string;
    frames: SceneFrameMsg[];
    meshes: SceneMeshMsg[];
    lattice: SceneLatticeMsg;
    controls: { control: string; thing: string; kind: string }[];
    radars: { name: string; frame: string; point: Numbers; boresight: Numbers }[];
    propellers: { name: string; frame: string; centre: Numbers; axis: Numbers; radius_m: number }[];
    displays: SceneDisplayMsg[];
}

export type VesselPart = 'surface' | 'body' | 'hull';

export interface PaintedMesh {
    mesh: Mesh;
    /** The signal of the mesh's frame (the name in /joint_states); '' for a frame that does not move. */
    joint: string;
    /** The mesh's frame is a moving surface (a flap or a moving panel). */
    flap: boolean;
    /** Largest strip index of the mesh's triangles (-1: none). */
    maxPanel: number;
    /** Largest ring index of the mesh's triangles (-1: none). */
    maxRing: number;
}

export interface VesselModel {
    root: Group;
    /** One link for each frame of the scene, by its name. */
    links: Record<string, Object3D>;
    painted: PaintedMesh[];
    /** The box of every vessel mesh at rest, body FSD, m. */
    bounds: Box3;
    /** What did not load and is not drawn (a display mesh), one line each, for the viewer. */
    warnings: string[];
    scene: CraftSceneMsg;
}

export interface VesselSceneState {
    vessel: VesselModel | null;
    error: string | null;
    /** A delivered scene is being built (its display meshes fetched). */
    building: boolean;
}

type Fetch = (uri: string) => Promise<Uint8Array>;

const toBuffer = (bytes: Uint8Array) =>
    bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;

/** A glTF material as a node material (cloud shadows need one), its colour and PBR values kept. */
function nodeMaterial(source: Material): MeshPhysicalNodeMaterial {
    const s = source as MeshStandardMaterial;
    const material = new MeshPhysicalNodeMaterial({
        color: s.color, metalness: s.metalness, roughness: s.roughness, map: s.map,
        side: s.side, transparent: s.transparent, opacity: s.opacity,
    });
    material.receivedShadowNode = cloudReceivedShadow;
    return material;
}

function onVessel(mesh: Mesh, part: VesselPart): void {
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.layers.enable(VESSEL_LAYER);                            // the water mirrors the boat
    mesh.userData.vesselPart = part;
}

/** The geometry of a scene mesh: three vertices for each triangle, each with the strip and the
 *  ring of its triangle. */
export function meshGeometry(m: SceneMeshMsg): BufferGeometry {
    const count = Math.floor(m.triangles.length / 3);
    if (m.strip.length !== count || m.ring.length !== count) {
        throw new Error(`mesh ${m.part} on ${m.frame}: ${count} triangles, ${m.strip.length} strips, ${m.ring.length} rings`);
    }
    const position = new Float32Array(9 * count);
    const strip = new Float32Array(3 * count);
    const ring = new Float32Array(3 * count);
    const points = m.points.length / 3;
    for (let k = 0; k < 3 * count; k++) {
        const i = m.triangles[k];
        if (!(i < points)) throw new Error(`mesh ${m.part} on ${m.frame}: point ${i} of ${points}`);
        position[3 * k] = m.points[3 * i];
        position[3 * k + 1] = m.points[3 * i + 1];
        position[3 * k + 2] = m.points[3 * i + 2];
        strip[k] = m.strip[Math.floor(k / 3)];
        ring[k] = m.ring[Math.floor(k / 3)];
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(position, 3));
    g.setAttribute('strip', new BufferAttribute(strip, 1));
    g.setAttribute('ring', new BufferAttribute(ring, 1));
    g.computeVertexNormals();
    return g;
}

/** "Display mesh not loaded: <file name>: <reason>" (ruling R-T10); a reason that starts with the
 *  uri (the bridge's fetch error) has it taken off. */
export function displayWarning(uri: string, reason: string): string {
    const name = uri.slice(uri.lastIndexOf('/') + 1);
    return `Display mesh not loaded: ${name}: ${reason.startsWith(`${uri}: `) ? reason.slice(uri.length + 2) : reason}`;
}

/** A display mesh (a .glb) with the matrix of the message (row-major). */
async function loadDisplay(d: SceneDisplayMsg, fetch: Fetch): Promise<Group> {
    if (d.matrix.length !== 16) throw new Error(`${d.uri}: matrix has ${d.matrix.length} values, not 16`);
    const bytes = await fetch(d.uri);
    const gltf = await new GLTFLoader().parseAsync(toBuffer(bytes), '');
    const group = new Group();
    group.matrixAutoUpdate = false;                // a placement can be a mirror: no decompose
    group.matrix.set(...(Array.from(d.matrix) as Parameters<Matrix4['set']>));
    group.add(gltf.scene);
    group.traverse((node) => {
        const mesh = node as Mesh;
        if (!mesh.isMesh) return;
        const old = mesh.material;
        mesh.material = Array.isArray(old) ? old.map(nodeMaterial) : nodeMaterial(old);
        (Array.isArray(old) ? old : [old]).forEach((m) => m.dispose());
        onVessel(mesh, 'hull');
    });
    return group;
}

export async function buildVessel(msg: CraftSceneMsg, fetch: Fetch): Promise<VesselModel> {
    const root = new Group();
    root.name = 'vessel';
    const links: Record<string, Object3D> = {};
    const frames = new Map<string, SceneFrameMsg>();
    for (const f of msg.frames) {
        if (frames.has(f.name)) throw new Error(`frame ${f.name} is in the scene two times`);
        frames.set(f.name, f);
        const link = new Group();
        link.name = f.name;
        link.userData.sceneFrame = f.name;
        link.userData.sceneKind = f.kind;
        links[f.name] = link;
        root.add(link);
    }
    const linkOf = (frame: string, what: string) => {
        const link = links[frame];
        if (!link) throw new Error(`${what}: frame ${frame} is not a frame of the scene`);
        return link;
    };

    const painted: PaintedMesh[] = [];
    const warnings: string[] = [];
    const built: Mesh[] = [];
    try {
        for (const m of msg.meshes) {
            const link = linkOf(m.frame, `mesh ${m.part}`);
            const frame = frames.get(m.frame)!;
            const surface = m.kind !== 'pod';
            const flap = frame.kind === 'surface';
            const material = new MeshPhysicalNodeMaterial({ color: flap ? FLAP_COLOUR : FOIL_COLOUR, roughness: 0.3, metalness: 0.0 });
            material.receivedShadowNode = cloudReceivedShadow;      // cloud shadows on the vessel
            const mesh = new Mesh(meshGeometry(m), material);
            mesh.name = m.part;
            built.push(mesh);
            onVessel(mesh, surface ? 'surface' : 'body');
            link.add(mesh);
            if (surface) {
                const most = (a: Numbers) => { let top = -1; for (let i = 0; i < a.length; i++) top = Math.max(top, a[i]); return top; };
                painted.push({ mesh, joint: frame.signal, flap, maxPanel: most(m.strip), maxRing: most(m.ring) });
            }
        }
        for (const p of msg.propellers) {
            const link = linkOf(p.frame, `propeller ${p.name}`);
            const material = new MeshPhysicalNodeMaterial({ color: FOIL_COLOUR, roughness: 0.3, metalness: 0.0, side: DoubleSide });
            material.receivedShadowNode = cloudReceivedShadow;
            const disc = new Mesh(new CircleGeometry(p.radius_m), material);   // segments: the three default
            disc.name = p.name;
            built.push(disc);
            disc.position.set(p.centre[0], p.centre[1], p.centre[2]);
            disc.quaternion.copy(new Quaternion().setFromUnitVectors(
                new Vector3(0, 0, 1), new Vector3(p.axis[0], p.axis[1], p.axis[2]).normalize()));
            onVessel(disc, 'body');
            link.add(disc);
        }
        // A display mesh is for the eye only (design D6, ruling R-T10): one that does not load
        // leaves the vessel without it and gives a warning.
        const displays = await Promise.all(msg.displays.map(async (d) => {
            try {
                const link = linkOf(d.frame, `display mesh ${d.uri}`);
                return { link, group: await loadDisplay(d, fetch) };
            } catch (e) {
                warnings.push(displayWarning(d.uri, (e as Error).message));
                return null;
            }
        }));
        for (const loaded of displays) if (loaded) loaded.link.add(loaded.group);
    } catch (e) {
        disposeTree(root);
        throw e;
    }

    // At rest (every link at the identity, the root not turned yet) the world matrix of a mesh is
    // its place in body FSD.
    root.updateMatrixWorld(true);
    const bounds = new Box3();
    const part = new Box3();
    root.traverse((o) => {
        const mesh = o as Mesh;
        if (!mesh.isMesh || !mesh.userData.vesselPart) return;
        mesh.userData.restMatrix = mesh.matrixWorld.clone();
        if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
        bounds.union(part.copy(mesh.geometry.boundingBox!).applyMatrix4(mesh.matrixWorld));
    });
    root.quaternion.copy(FSD_TO_VESSEL);
    for (const w of warnings) console.warn(`[vessel] ${w}`);
    return { root, links, painted, bounds, scene: msg, warnings };
}

/** The name of the body frame of the scene (the frame of the kind "body": the scene's body FSD). */
export function bodyFrame(vessel: VesselModel): string {
    return vessel.scene.frames.find((f) => f.kind === 'body')?.name ?? '';
}

/** A mesh of the attitude widget: a vessel mesh's geometry (shared) and its place at rest in body
 *  FSD. The widget has its own renderer: it makes its own meshes and materials. */
export interface AttitudeMesh { geometry: BufferGeometry; matrix: Matrix4; part: VesselPart }

/** What the attitude widget draws: the display meshes (the hull) if the scene has one, else the
 *  vessel meshes (live desk design 7.8). */
export function attitudeMeshes(vessel: VesselModel): AttitudeMesh[] {
    const all: AttitudeMesh[] = [];
    vessel.root.traverse((o) => {
        const mesh = o as Mesh;
        if (!mesh.isMesh || !mesh.userData.vesselPart) return;
        all.push({ geometry: mesh.geometry, matrix: mesh.userData.restMatrix as Matrix4, part: mesh.userData.vesselPart });
    });
    const hull = all.filter((m) => m.part === 'hull');
    return hull.length ? hull : all;
}

function disposeTree(root: Object3D): void {
    root.traverse((node) => {
        const mesh = node as Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        (Array.isArray(mesh.material) ? mesh.material : [mesh.material]).forEach((m) => m.dispose());
    });
}

export function disposeVessel(vessel: VesselModel): void {
    disposeTree(vessel.root);
}

/** What names a drawn vessel (module comment): a scene with the same key draws the same vessel. */
const vesselKey = (m: CraftSceneMsg) => JSON.stringify([
    m.shape_id, m.mechanism_id, m.mesh_id,
    m.displays.map((d) => [d.uri, d.frame, Array.from(d.matrix)]),
    m.propellers.map((p) => [p.name, p.frame, Array.from(p.centre), Array.from(p.axis), p.radius_m]),
]);

/** A deep copy of a decoded message: its typed arrays can be views on the socket's buffer. */
function own<T>(value: T): T {
    if (ArrayBuffer.isView(value)) return (value as unknown as { slice(): T }).slice();
    if (Array.isArray(value)) return value.map(own) as T;
    if (value && typeof value === 'object') {
        return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, own(v)])) as T;
    }
    return value;
}

export function createVesselScene(fetch: Fetch): Readable<VesselSceneState> {
    let state: VesselSceneState = { vessel: null, error: null, building: false };
    const listeners = new Set<(s: VesselSceneState) => void>();
    const set = (s: VesselSceneState) => {
        state = s;
        listeners.forEach((l) => l(s));
    };
    let requested: string | null = null;
    let generation = 0;
    watchTopics((topic) => topic === SCENE_TOPIC, (_topic, message: CraftSceneMsg) => {
        const key = vesselKey(message);
        if (key === requested) return;
        requested = key;
        const mine = ++generation;
        const current = state.vessel;
        if (current && key === vesselKey(current.scene) && current.warnings.length === 0) {
            set({ vessel: current, error: null, building: false });
            return;
        }
        set({ vessel: current, error: null, building: true });
        buildVessel(own(message), fetch).then(
            (built) => {
                if (mine !== generation) return disposeVessel(built);
                const old = state.vessel;
                // A vessel with warnings (a display mesh not loaded, maybe for a passing cause) is
                // built again when its scene comes again (a reconnect).
                if (built.warnings.length) requested = null;
                set({ vessel: built, error: null, building: false });
                if (old) disposeVessel(old);
            },
            (e: Error) => {
                if (mine !== generation) return;
                requested = state.vessel ? vesselKey(state.vessel.scene) : null;
                console.error(`[vessel] scene failed: ${e.message}`);
                set({ vessel: state.vessel, error: e.message, building: false });
            },
        );
    });
    return readable(state, (setStore) => {
        setStore(state);
        listeners.add(setStore);
        return () => { listeners.delete(setStore); };
    });
}

export const vesselScene = createVesselScene((uri) => rosConnection.fetchAsset(uri));
