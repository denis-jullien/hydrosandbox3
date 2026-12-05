import { afterEach, expect, test, vi } from "vitest";
import { BufferGeometry, Material, type Object3D } from "three/webgpu";
import { CraftView, type Later } from "./craft.ts";
import { buildTree } from "./pick.ts";
import {
  disposeReference,
  referenceObjects,
  TREE_LATER_TRIANGLES,
} from "./references.ts";
import { Link } from "#lib/link/client.ts";
import type {
  PartMessage,
  ReferenceRead,
  SceneMessage,
} from "#lib/link/protocol.ts";
import { Session, type ReferenceData } from "#lib/link/session.svelte.ts";
import { recorded, type Recorded } from "#lib/testing/record.ts";
import { craftSceneOf } from "#lib/testing/drawn.ts";
import { fakeSockets, type FakeSocket } from "#lib/testing/socket.ts";

afterEach(() => {
  vi.restoreAllMocks();
});

const record = recorded();
const sceneOf = () =>
  record.find(({ message }) => message.type === "scene")!
    .message as SceneMessage;
const partOf = (name: string) =>
  record.find(
    ({ message }) => message.type === "part" && message.name === name,
  )!;
const referenceOf = () =>
  record.find(({ message }) => message.type === "reference")!;

/** A session that got the whole record, and a view synced on it. */
function synced() {
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  const socket: FakeSocket = sockets.made[0];
  socket.open();
  socket.play(record);
  const view = new CraftView();
  const sync = () =>
    view.sync(craftSceneOf(session.scene), session.parts, session.references);
  return { session, socket, view, sync };
}

/** Each geometry and each material under `root`, one time each. */
function resources(root: Object3D) {
  const geometries = new Set<BufferGeometry>();
  const materials = new Set<Material>();
  root.traverse((object) => {
    const { geometry, material } = object as {
      geometry?: BufferGeometry;
      material?: Material | Material[];
    };
    if (geometry) geometries.add(geometry);
    for (const each of [material ?? []].flat()) materials.add(each);
  });
  return { geometries, materials };
}

test("after the whole record, one entry for each part of the scene and one reference", () => {
  const { session, view, sync } = synced();
  expect(sync()).toBe(true);
  expect([...view.parts.keys()]).toEqual(
    session.scene!.parts.map((part) => part.name),
  );
  expect([...view.references.keys()]).toEqual(["planform"]);
  // a loft, a lattice and outlines for each part; one mesh for the one group of the reference
  expect(view.group.children).toHaveLength(7 * 3 + 1);
  const foil = view.parts.get("front_foil")!;
  // the visible flags belong to the layer state (show.ts), not to the sync
  expect(foil.lattice.geometry.instanceCount).toBeGreaterThan(0);
});

test("a second sync with the same data adds and disposes nothing", () => {
  const { view, sync } = synced();
  sync();
  const before = [...view.group.children];
  const geometry = vi.spyOn(BufferGeometry.prototype, "dispose");
  const material = vi.spyOn(Material.prototype, "dispose");
  expect(sync()).toBe(false);
  expect(view.group.children).toEqual(before);
  expect(geometry).not.toHaveBeenCalled();
  expect(material).not.toHaveBeenCalled();
});

test("a part whose hash changed is disposed and made again; the others stay", () => {
  const { socket, view, sync } = synced();
  sync();
  const old = view.parts.get("front_foil")!;
  const others = [...view.parts].filter(([name]) => name !== "front_foil");
  const geometry = vi.spyOn(old.loft.geometry, "dispose");
  const material = vi.spyOn(old.loft.material, "dispose");
  const scene = sceneOf();
  const part = partOf("front_foil");
  const changed: Recorded = {
    frames: part.frames,
    message: { ...(part.message as PartMessage), hash: "0123456789abcdef" },
  };
  socket.play([
    {
      message: {
        ...scene,
        generation: 2,
        parts: scene.parts.map((part) =>
          part.name === "front_foil"
            ? { ...part, hash: "0123456789abcdef" }
            : part,
        ),
      },
      frames: [],
    },
    changed,
  ]);
  expect(sync()).toBe(true);
  expect(geometry).toHaveBeenCalledTimes(1);
  expect(material).toHaveBeenCalledTimes(1);
  expect(old.loft.parent).toBe(null);
  const made = view.parts.get("front_foil")!;
  expect(made).not.toBe(old);
  expect(made.loft.parent).toBe(view.group);
  for (const [name, objects] of others) {
    expect(view.parts.get(name)).toBe(objects);
  }
});

test("a part that the new scene does not name is disposed and removed", () => {
  const { socket, view, sync } = synced();
  sync();
  const old = view.parts.get("rudder_port")!;
  const geometry = vi.spyOn(old.loft.geometry, "dispose");
  const scene = sceneOf();
  socket.play([
    {
      message: {
        ...scene,
        generation: 2,
        parts: scene.parts.filter((part) => part.name !== "rudder_port"),
      },
      frames: [],
    },
  ]);
  expect(sync()).toBe(true);
  expect(view.parts.has("rudder_port")).toBe(false);
  expect(geometry).toHaveBeenCalledTimes(1);
  expect(view.group.children).toHaveLength(6 * 3 + 1);
});

test("dispose() disposes each geometry and material one time", () => {
  const { socket, view, sync } = synced();
  // a second reference with two groups: two meshes on one geometry
  const found = referenceOf();
  const message = found.message as ReferenceRead;
  socket.play([
    {
      frames: found.frames,
      message: {
        ...message,
        name: "two",
        groups: [
          { ...message.groups[0], name: "left", first: 0, count: 3 },
          { ...message.groups[0], name: "right", first: 3, count: 1 },
        ],
      },
    },
  ]);
  sync();
  expect(view.references.get("two")?.size).toBe(2);
  const { geometries, materials } = resources(view.group);
  const spies = [...geometries, ...materials].map((each) =>
    vi.spyOn(each, "dispose"),
  );
  expect(spies.length).toBeGreaterThan(7 * 3 * 2);
  view.dispose();
  for (const spy of spies) expect(spy).toHaveBeenCalledTimes(1);
  expect(view.group.children).toHaveLength(0);
  expect(view.parts.size).toBe(0);
  expect(view.references.size).toBe(0);
});

/** A reference of `count` triangles (a strip along x, one group), as the session holds it. */
function strip(count: number, hash = "s"): ReferenceData {
  const points = new Float32Array((count + 2) * 3);
  for (let k = 0; k < count + 2; k += 1)
    points.set([k * 0.01, k % 2, 0], 3 * k);
  const triangles = new Uint32Array(count * 3);
  for (let k = 0; k < count; k += 1) triangles.set([k, k + 1, k + 2], 3 * k);
  const message = {
    type: "reference",
    t_s: 0,
    name: "strip",
    file: "strip.stl",
    hash,
    deflection_m: null,
    notes: [],
    groups: [
      { name: "all", layer: [], colour: null, visible: true, first: 0, count },
    ],
  } as unknown as ReferenceRead;
  return { message, arrays: { points, triangles }, current: true };
}

/** A `Later` that keeps each job; `cancelled` holds the index of each job cancelled. */
function fakeLater() {
  const jobs: (() => void)[] = [];
  const cancelled: number[] = [];
  const later: Later = (job) => {
    const k = jobs.push(job) - 1;
    return () => cancelled.push(k);
  };
  return { jobs, cancelled, later };
}

const geometryOf = (view: CraftView, name = "strip") =>
  view.references.get(name)!.values().next().value!.geometry;

test("a reference of more than TREE_LATER_TRIANGLES gets its search tree only when `later` runs; a small one at once", () => {
  const { jobs, later } = fakeLater();
  const view = new CraftView(undefined, undefined, later);
  view.sync(
    null,
    new Map(),
    new Map([["strip", strip(TREE_LATER_TRIANGLES + 1)]]),
  );
  expect(geometryOf(view).boundsTree).toBeUndefined();
  expect(jobs).toHaveLength(1);
  jobs[0]();
  expect(geometryOf(view).boundsTree).toBeDefined();
  expect(view.treeMs.get("strip")).toBeGreaterThanOrEqual(0);
  const small = new CraftView(undefined, undefined, later);
  small.sync(
    null,
    new Map(),
    new Map([["strip", strip(TREE_LATER_TRIANGLES)]]),
  );
  expect(geometryOf(small).boundsTree).toBeDefined();
  expect(jobs).toHaveLength(1); // no job for the small one
  view.dispose();
  small.dispose();
});

test("dispose before the job cancels the job; the geometry has no tree", () => {
  const { jobs, cancelled, later } = fakeLater();
  const view = new CraftView(undefined, undefined, later);
  view.sync(
    null,
    new Map(),
    new Map([["strip", strip(TREE_LATER_TRIANGLES + 1)]]),
  );
  const geometry = geometryOf(view);
  view.dispose();
  expect(jobs).toHaveLength(1);
  expect(cancelled).toEqual([0]);
  expect(geometry.boundsTree ?? null).toBeNull();
});

test("a new message of the reference before the job cancels the old job and asks for a new one", () => {
  const { jobs, cancelled, later } = fakeLater();
  const view = new CraftView(undefined, undefined, later);
  view.sync(
    null,
    new Map(),
    new Map([["strip", strip(TREE_LATER_TRIANGLES + 1)]]),
  );
  const old = geometryOf(view);
  view.sync(
    null,
    new Map(),
    new Map([["strip", strip(TREE_LATER_TRIANGLES + 1, "t")]]),
  );
  expect(cancelled).toEqual([0]);
  expect(jobs).toHaveLength(2);
  expect(view.removed.references).toEqual(new Set(["strip"]));
  jobs[1]();
  expect(geometryOf(view)).not.toBe(old);
  expect(geometryOf(view).boundsTree).toBeDefined();
  expect(old.boundsTree ?? null).toBeNull();
  view.dispose();
});

test("disposeReference frees the search tree of the geometry", () => {
  const data = strip(10);
  const meshes = referenceObjects(data.message as ReferenceRead, data.arrays!);
  const geometry = meshes.values().next().value!.geometry;
  buildTree(geometry);
  expect(geometry.boundsTree).toBeDefined();
  disposeReference(meshes);
  expect(geometry.boundsTree ?? null).toBeNull();
});

test("`removed` names the parts and the references that the last sync removed or made again", () => {
  const { socket, view, sync } = synced();
  sync();
  expect(view.removed.parts.size).toBe(0);
  const scene = sceneOf();
  const part = partOf("front_foil");
  socket.play([
    {
      message: {
        ...scene,
        generation: 2,
        parts: scene.parts.map((p) =>
          p.name === "front_foil" ? { ...p, hash: "0123456789abcdef" } : p,
        ),
      },
      frames: [],
    },
    {
      frames: part.frames,
      message: { ...(part.message as PartMessage), hash: "0123456789abcdef" },
    },
  ]);
  sync();
  expect(view.removed.parts).toEqual(new Set(["front_foil"]));
  expect(view.removed.references.size).toBe(0);
  sync();
  expect(view.removed.parts.size).toBe(0); // only the last sync
});
