// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Box3, BoxGeometry, BufferGeometry, Color, Mesh, MeshStandardMaterial, Vector3 } from 'three';
import { MeshPhysicalNodeMaterial } from 'three/webgpu';
import { GLTFExporter } from 'three/examples/jsm/exporters/GLTFExporter.js';
import { STLExporter } from 'three/examples/jsm/exporters/STLExporter.js';
import { buildDescription, FLAP_COLOUR, FOIL_COLOUR, vesselDescription, type DescriptionState } from './description';
import { VESSEL_LAYER } from '$lib/sim/layers';

// The store's collaborators: `watchTopics` hands its handler to the test, the bridge's asset
// fetch goes to whatever `ros.fetch` the test installs.
const ros = vi.hoisted(() => ({
    handler: null as null | ((topic: string, message: { data: string }) => void),
    fetch: (_uri: string): Promise<Uint8Array> => Promise.reject(new Error('no bridge')),
}));
vi.mock('$lib/ros/topics', () => ({
    watchTopics: (_match: unknown, onMessage: (topic: string, message: { data: string }) => void) => {
        ros.handler = onMessage;
        return () => { ros.handler = null; };
    },
}));
vi.mock('$lib/stores/ros-connection', () => ({
    rosConnection: { fetchAsset: (uri: string) => ros.fetch(uri) },
}));

const stl = (widthSegments = 1) => {
    const bytes = new STLExporter().parse(new Mesh(new BoxGeometry(1, 1, 1, widthSegments)), { binary: true }) as DataView;
    return new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength).slice();
};
const panels = (facets: number, panel: number) => {
    const out = new Uint8Array(2 * facets);
    const view = new DataView(out.buffer);
    for (let f = 0; f < facets; f++) view.setUint16(2 * f, panel, true);
    return out;
};

const URDF = `<robot name="t">
  <link name="base_link"/>
  <link name="wing"><visual><geometry><mesh filename="file:///d/meshes/wing.stl"/></geometry></visual></link>
  <link name="flap_P_link"><visual><geometry><mesh filename="file:///d/meshes/flap_P_link.stl"/></geometry></visual></link>
  <link name="hull"><visual><geometry><mesh filename="file:///d/meshes/hull.stl"/></geometry></visual></link>
  <joint name="wing_joint" type="fixed"><parent link="base_link"/><child link="wing"/></joint>
  <joint name="flap_P" type="revolute"><parent link="wing"/><child link="flap_P_link"/><axis xyz="0 1 0"/><limit lower="-0.5" upper="0.5" effort="1" velocity="1"/></joint>
  <joint name="hull_joint" type="fixed"><parent link="base_link"/><child link="hull"/></joint>
</robot>`;

function fakeBridge(assets: Record<string, Uint8Array>) {
    const asked: string[] = [];
    const fetch = (uri: string) => {
        asked.push(uri);
        return uri in assets ? Promise.resolve(assets[uri]) : Promise.reject(new Error(`${uri}: refused`));
    };
    return { asked, fetch };
}

describe('buildDescription', () => {
    it('loads every mesh through the bridge and paints the ones with a sidecar', async () => {
        const box = stl();                                  // 12 facets
        const bridge = fakeBridge({
            'file:///d/meshes/wing.stl': box, 'file:///d/meshes/wing.panels': panels(12, 3),
            'file:///d/meshes/flap_P_link.stl': box, 'file:///d/meshes/flap_P_link.panels': panels(12, 1),
            'file:///d/meshes/hull.stl': box,
        });
        const d = await buildDescription(URDF, bridge.fetch);
        expect(Object.keys(d.robot.joints).sort()).toEqual(['flap_P', 'hull_joint', 'wing_joint']);
        const painted = Object.fromEntries(d.painted.map((p) => [p.joint, p]));
        expect(Object.keys(painted).sort()).toEqual(['flap_P', 'wing_joint']);
        expect(painted.flap_P.flap).toBe(true);
        expect(painted.flap_P.maxPanel).toBe(1);
        expect(painted.wing_joint.flap).toBe(false);
        expect(painted.wing_joint.maxPanel).toBe(3);
        const attribute = painted.wing_joint.mesh.geometry.getAttribute('panel');
        expect(attribute.count).toBe(36);
        expect((painted.flap_P.mesh.material as any).color.getHexString()).toBe(FLAP_COLOUR.slice(1));
        expect((painted.wing_joint.mesh.material as any).color.getHexString()).toBe(FOIL_COLOUR.slice(1));
        expect(bridge.asked).toContain('file:///d/meshes/hull.panels');   // asked, refused, unpainted
    });
    it("puts every vessel mesh on the water mirror's layer (the boat reflected; the overlays added later stay out)", async () => {
        const box = stl();
        const bridge = fakeBridge({ 'file:///d/meshes/wing.stl': box, 'file:///d/meshes/flap_P_link.stl': box, 'file:///d/meshes/hull.stl': box });
        const d = await buildDescription(URDF, bridge.fetch);
        const meshes: Mesh[] = [];
        d.robot.traverse((o) => { if ((o as Mesh).isMesh) meshes.push(o as Mesh); });
        expect(meshes.length).toBeGreaterThan(0);
        for (const m of meshes) expect(m.layers.isEnabled(VESSEL_LAYER)).toBe(true);
    });
    it('leaves a mesh whose sidecar does not match unpainted', async () => {
        const bridge = fakeBridge({
            'file:///d/meshes/wing.stl': stl(), 'file:///d/meshes/wing.panels': panels(5, 0),
            'file:///d/meshes/flap_P_link.stl': stl(), 'file:///d/meshes/hull.stl': stl(),
        });
        const d = await buildDescription(URDF, bridge.fetch);
        expect(d.painted).toEqual([]);
    });
    it('warns once when no mesh got a sidecar (a simulator that predates panel paint)', async () => {
        const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
        const bridge = fakeBridge({
            'file:///d/meshes/wing.stl': stl(), 'file:///d/meshes/flap_P_link.stl': stl(),
            'file:///d/meshes/hull.stl': stl(),
        });
        const d = await buildDescription(URDF, bridge.fetch);
        expect(d.painted).toEqual([]);
        expect(warn).toHaveBeenCalledTimes(1);
        expect(warn.mock.calls[0][0]).toMatch('no .panels sidecars served');
        warn.mockRestore();
    });
    it("keeps the hull's refused sidecar silent when other meshes are painted", async () => {
        const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
        const bridge = fakeBridge({
            'file:///d/meshes/wing.stl': stl(), 'file:///d/meshes/wing.panels': panels(12, 0),
            'file:///d/meshes/flap_P_link.stl': stl(), 'file:///d/meshes/hull.stl': stl(),
        });
        const d = await buildDescription(URDF, bridge.fetch);
        expect(d.painted).toHaveLength(1);
        expect(warn).not.toHaveBeenCalled();
        warn.mockRestore();
    });
    it("shows a glTF hull in its own materials, turned from glTF's y up into the link frame", async () => {
        const part = new Mesh(new BoxGeometry(2, 1, 0.5), new MeshStandardMaterial({ color: '#c01010', metalness: 0.5, roughness: 0.25 }));
        const glb = new Uint8Array(await new GLTFExporter().parseAsync(part, { binary: true }) as ArrayBuffer);
        const urdf = URDF.replace('file:///d/meshes/hull.stl', 'file:///d/meshes/hull.glb');
        const bridge = fakeBridge({ 'file:///d/meshes/wing.stl': stl(), 'file:///d/meshes/flap_P_link.stl': stl(), 'file:///d/meshes/hull.glb': glb });
        const d = await buildDescription(urdf, bridge.fetch);
        expect(bridge.asked).not.toContain('file:///d/meshes/hull.panels');   // a glTF has no sidecar
        const hull: Mesh[] = [];
        d.robot.links.hull.traverse((o) => { if ((o as Mesh).isMesh) hull.push(o as Mesh); });
        expect(hull).toHaveLength(1);
        const material = hull[0].material as MeshPhysicalNodeMaterial;
        expect(material.isNodeMaterial).toBe(true);
        expect(material.color.getHexString()).toBe(new Color('#c01010').getHexString());
        expect([material.metalness, material.roughness]).toEqual([0.5, 0.25]);
        expect(hull[0].layers.isEnabled(VESSEL_LAYER)).toBe(true);
        // glTF (x, y, z) -> link (x, −z, y): the box's 1 m (glTF y) spans the link's z.
        d.robot.updateMatrixWorld(true);
        const size = new Box3().setFromObject(hull[0]).getSize(new Vector3());
        expect([size.x, size.y, size.z].map((v) => +v.toFixed(6))).toEqual([2, 0.5, 1]);
    });
    it('fails when a mesh cannot be fetched', async () => {
        const bridge = fakeBridge({ 'file:///d/meshes/wing.stl': stl() });
        await expect(buildDescription(URDF, bridge.fetch)).rejects.toThrow('refused');
    });
});

// One-link URDF whose mesh lives under `file:///<name>/`; `segments` makes each URDF's geometry
// recognisable by its vertex count (1 → 12 facets, 2 → 20, 3 → 28). The mesh is a hull (no
// sidecar), so the built geometry is welded + creased: VERTICES are its indexed vertex counts.
const oneLink = (name: string) =>
    `<robot name="${name}"><link name="base_link"><visual><geometry>` +
    `<mesh filename="file:///${name}/meshes/hull.stl"/></geometry></visual></link></robot>`;
const A = oneLink('a'), B = oneLink('b'), C = oneLink('c');
const VERTICES: Record<string, number> = { a: 24, b: 32 };

describe('vesselDescription', () => {
    let state: DescriptionState;
    let stop: (() => void) | null = null;
    const asked: string[] = [];
    const gates = new Map<string, { open: () => void; opened: Promise<void> }>();
    const refused = new Set<string>();

    function gate(name: string) {
        let open!: () => void;
        const opened = new Promise<void>((resolve) => { open = resolve; });
        gates.set(name, { open, opened });
        return open;
    }

    function start() {
        ros.fetch = async (uri) => {
            asked.push(uri);
            const name = /^file:\/\/\/(\w+)\//.exec(uri)![1];
            await gates.get(name)?.opened;
            if (!uri.endsWith('.stl') || refused.has(name)) throw new Error(`${uri}: refused`);
            return stl({ a: 1, b: 2, c: 3 }[name]);
        };
        stop = vesselDescription.subscribe((s) => { state = s; });
    }
    const deliver = (urdf: string) => ros.handler!('/robot_description', { data: urdf });
    const stlFetches = (name: string) => asked.filter((u) => u === `file:///${name}/meshes/hull.stl`).length;
    const settle = () => new Promise((resolve) => setTimeout(resolve, 20));
    const disposedVertexCounts = (spy: { mock: { contexts: unknown[] } }) =>
        spy.mock.contexts.map((g) => (g as BufferGeometry).getAttribute('position')?.count);

    afterEach(() => {
        stop?.();
        stop = null;
        asked.length = 0;
        gates.clear();
        refused.clear();
        vi.restoreAllMocks();
    });

    it('reports building from a delivered URDF until its robot lands (the overlay: not waiting for the topic)', async () => {
        start();
        expect(state.building).toBe(false);
        const open = gate('a');
        deliver(A);
        expect(state.building).toBe(true);
        expect(state.description).toBeNull();
        open();
        await vi.waitFor(() => expect(state.description?.urdf).toBe(A));
        expect(state.building).toBe(false);
    });

    it('stops reporting building when a build fails', async () => {
        start();
        refused.add('c');
        deliver(C);
        await vi.waitFor(() => expect(state.error).toMatch('refused'));
        expect(state.building).toBe(false);
    });

    it('builds the same URDF once, however often it is delivered', async () => {
        start();
        const open = gate('a');
        deliver(A);
        deliver(A);                                         // during its own build
        open();
        await vi.waitFor(() => expect(state.description?.urdf).toBe(A));
        deliver(A);                                         // a reconnect's re-delivery
        await settle();
        expect(stlFetches('a')).toBe(1);
        expect(state.description?.urdf).toBe(A);
    });

    it('replaces the robot with a new URDF and disposes the old one', async () => {
        start();
        deliver(A);
        await vi.waitFor(() => expect(state.description?.urdf).toBe(A));
        const dispose = vi.spyOn(BufferGeometry.prototype, 'dispose');
        deliver(B);
        await vi.waitFor(() => expect(state.description?.urdf).toBe(B));
        expect(disposedVertexCounts(dispose)).toEqual([VERTICES.a]);
        expect(state.error).toBeNull();
    });

    it('discards a build superseded before it lands', async () => {
        start();
        const openA = gate('a'), openB = gate('b');
        const dispose = vi.spyOn(BufferGeometry.prototype, 'dispose');
        deliver(A);
        deliver(B);
        openB();
        openA();
        await settle();
        expect(state.description?.urdf).toBe(B);
        expect(disposedVertexCounts(dispose)).toEqual([VERTICES.a]);
    });

    it('keeps the previous robot and reports the error when a build fails, and retries it on re-delivery', async () => {
        start();
        deliver(A);
        await vi.waitFor(() => expect(state.description?.urdf).toBe(A));
        refused.add('c');
        deliver(C);
        await vi.waitFor(() => expect(state.error).toMatch('refused'));
        expect(state.description?.urdf).toBe(A);
        refused.delete('c');
        deliver(C);
        await vi.waitFor(() => expect(state.description?.urdf).toBe(C));
        expect(state.error).toBeNull();
        expect(stlFetches('c')).toBe(2);
    });

    it('goes back to the current URDF when it is re-delivered while another builds', async () => {
        start();
        deliver(A);
        await vi.waitFor(() => expect(state.description?.urdf).toBe(A));
        const robotA = state.description!.robot;
        const openB = gate('b');
        const dispose = vi.spyOn(BufferGeometry.prototype, 'dispose');
        deliver(B);
        deliver(A);
        openB();
        await settle();
        expect(state.description?.urdf).toBe(A);
        expect(state.description?.robot).toBe(robotA);
        expect(stlFetches('a')).toBe(1);
        expect(disposedVertexCounts(dispose)).toEqual([VERTICES.b]);
    });
});
