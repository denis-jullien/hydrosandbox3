// Vessel description: the latched `/robot_description` URDF (fcs-sandbox2
// fcs_apps.description) → a urdf-loader robot. Meshes are `file://` URIs fetched through
// foxglove_bridge's asset service. A `.glb` mesh (a hull shown in its own materials,
// fcs-sandbox2 HullDefinition.display_materials) keeps them, turned from glTF's y up into its
// link's frame; beside each STL the bridge may serve a `.panels` sidecar (one
// uint16 lifting-line panel index per facet) — those meshes get a per-vertex `panel` attribute
// and are the ones the panel paint colours. A refused sidecar (the hull) leaves the mesh plain;
// a mismatched one is logged and left plain; a build where no mesh got one warns once (a
// simulator that predates panel paint). A URDF equal to the latest requested one (a
// reconnect's re-delivery, or a duplicate during its own build) is ignored; a new one replaces
// the robot, and going back to the current URDF while another builds cancels that build. A
// failed build keeps the previous robot and lets the same URDF be retried on re-delivery. The state
// says when a delivered URDF is building (the viewer's overlay: the topic has arrived).

import { VESSEL_LAYER } from '$lib/sim/layers';
import { readable } from 'svelte/store';
import { BufferAttribute, Group, Mesh, MeshStandardMaterial, type Material, type Object3D } from 'three';
import { MeshPhysicalNodeMaterial } from 'three/webgpu';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import URDFLoader, { type URDFJoint, type URDFRobot } from 'urdf-loader';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';
import { expandFacetPanels } from './panels';
import { smoothHullGeometry } from './geometry';

export const DESCRIPTION_TOPIC = '/robot_description';
export const FOIL_COLOUR = '#1f2937';
export const FLAP_COLOUR = '#ea580c';
export const HULL_COLOUR = '#22314f';

export interface PaintedMesh {
    mesh: Mesh;
    /** URDF name of the joint above the mesh's link (a flap's joint = its control name). */
    joint: string;
    /** The joint moves (a flap), as opposed to a wing link's fixed joint. */
    flap: boolean;
    /** Largest panel index in the mesh's sidecar. */
    maxPanel: number;
}

export interface VesselDescription {
    urdf: string;
    robot: URDFRobot;
    painted: PaintedMesh[];
}

export interface DescriptionState {
    description: VesselDescription | null;
    error: string | null;
    /** A delivered URDF is being built (its meshes fetched and prepared). */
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

/** A glTF mesh in its own materials. glTF is y up (glTF 2.0 §3.4): a quarter turn about x maps
 *  the file's (x, y, z) to the link's (x, −z, y), the turn fcs-sandbox2 wrote it against. */
async function loadGltf(bytes: Uint8Array): Promise<Group> {
    const gltf = await new GLTFLoader().parseAsync(toBuffer(bytes), '');
    const root = new Group();
    gltf.scene.rotation.x = Math.PI / 2;
    root.add(gltf.scene);
    root.traverse((node) => {
        const mesh = node as Mesh;
        if (!mesh.isMesh) return;
        const old = mesh.material;
        mesh.material = Array.isArray(old) ? old.map(nodeMaterial) : nodeMaterial(old);
        (Array.isArray(old) ? old : [old]).forEach((m) => m.dispose());
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        mesh.layers.enable(VESSEL_LAYER);                        // the water mirrors the boat
    });
    return root;
}

async function loadMesh(
    uri: string, fetch: Fetch,
): Promise<{ mesh: Object3D; maxPanel: number | null; sidecar: boolean }> {
    if (uri.endsWith('.glb')) return { mesh: await loadGltf(await fetch(uri)), maxPanel: null, sidecar: false };
    const sidecarUri = uri.replace(/\.stl$/, '.panels');
    const [stl, sidecar] = await Promise.all([
        fetch(uri),
        sidecarUri === uri ? Promise.resolve(null) : fetch(sidecarUri).catch(() => null),
    ]);
    const geometry = new STLLoader().parse(toBuffer(stl));
    let maxPanel: number | null = null;
    if (sidecar) {
        try {
            const panel = expandFacetPanels(toBuffer(sidecar), geometry.getAttribute('position').count);
            geometry.setAttribute('panel', new BufferAttribute(panel, 1));
            maxPanel = panel.reduce((m, p) => Math.max(m, p), 0);
        } catch (e) {
            console.error(`[vessel] ${sidecarUri}: ${(e as Error).message}; mesh left unpainted`);
        }
    }
    // The hull (no sidecar) gets smooth creased normals and a clearcoat paint; foils keep their
    // flat per-facet normals (panel paint; toCreasedNormals hashes at 1 cm, which would blend
    // across thin trailing edges) and are re-materialled by paint.ts.
    const hull = maxPanel === null;
    const material = hull
        ? new MeshPhysicalNodeMaterial({
            color: HULL_COLOUR, roughness: 0.35, metalness: 0.0, clearcoat: 1.0, clearcoatRoughness: 0.08,
        })
        : new MeshPhysicalNodeMaterial({ color: FOIL_COLOUR, roughness: 0.3, metalness: 0.0 });
    material.receivedShadowNode = cloudReceivedShadow;         // cloud shadows on the vessel
    const mesh = new Mesh(hull ? smoothHullGeometry(geometry) : geometry, material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.layers.enable(VESSEL_LAYER);                            // the water mirrors the boat
    return { mesh, maxPanel, sidecar: sidecar !== null };
}

function jointAbove(mesh: Object3D): URDFJoint | null {
    let node: Object3D | null = mesh.parent;
    while (node && !(node as { isURDFLink?: boolean }).isURDFLink) node = node.parent;
    const joint = node?.parent as (URDFJoint & { isURDFJoint?: boolean }) | null | undefined;
    return joint?.isURDFJoint ? joint : null;
}

export async function buildDescription(
    urdf: string, fetch: Fetch = (uri) => rosConnection.fetchAsset(uri),
): Promise<VesselDescription> {
    const loader = new URDFLoader();
    const loads: Promise<void>[] = [];
    const painted: PaintedMesh[] = [];
    let sidecars = 0;
    loader.loadMeshCb = (path, _manager, _material, done) => {
        loads.push(loadMesh(path, fetch).then(({ mesh, maxPanel, sidecar }) => {
            done(mesh);
            if (sidecar) sidecars++;
            if (maxPanel !== null) painted.push({ mesh: mesh as Mesh, maxPanel, joint: '', flap: false });
        }));
    };
    const robot = loader.parse(urdf);
    await Promise.all(loads);
    if (loads.length > 0 && sidecars === 0) {
        console.warn('[vessel] no .panels sidecars served; the simulator predates panel paint (meshes unpainted)');
    }
    for (const p of painted) {
        const joint = jointAbove(p.mesh);
        p.joint = joint?.urdfName ?? '';
        p.flap = joint !== null && joint.jointType !== 'fixed';
        if (p.flap) (p.mesh.material as MeshPhysicalNodeMaterial).color.set(FLAP_COLOUR);
    }
    return { urdf, robot, painted };
}

export function disposeDescription(description: VesselDescription): void {
    description.robot.traverse((node) => {
        const mesh = node as Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        (Array.isArray(mesh.material) ? mesh.material : [mesh.material]).forEach((m) => m.dispose());
    });
}

export const vesselDescription = readable<DescriptionState>({ description: null, error: null, building: false }, (set) => {
    let current: VesselDescription | null = null;
    let requested: string | null = null;
    let generation = 0;
    const stop = watchTopics((topic) => topic === DESCRIPTION_TOPIC, (_topic, message: { data: string }) => {
        if (message.data === requested) return;
        requested = message.data;
        const mine = ++generation;
        if (message.data === current?.urdf) {
            set({ description: current, error: null, building: false });
            return;
        }
        set({ description: current, error: null, building: true });
        buildDescription(message.data).then(
            (built) => {
                if (mine !== generation) return disposeDescription(built);
                const old = current;
                current = built;
                set({ description: built, error: null, building: false });
                if (old) disposeDescription(old);
            },
            (e: Error) => {
                if (mine !== generation) return;
                requested = current?.urdf ?? null;
                console.error(`[vessel] description failed: ${e.message}`);
                set({ description: current, error: e.message, building: false });
            },
        );
    });
    return () => {
        stop();
        generation++;
        if (current) disposeDescription(current);
        current = null;
        requested = null;
    };
});
