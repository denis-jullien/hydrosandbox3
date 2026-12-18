import { expect, test } from "vitest";
import { Box3, Matrix4, Vector3, type Object3D } from "three/webgpu";
import type { LiveState } from "#lib/live/state.svelte.ts";
import { Link } from "#lib/link/client.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { drawn } from "#lib/testing/drawn.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import { madeLatticesOf } from "#lib/testing/made.ts";
import {
  LIVE_MINIPOC_STEPS,
  liveStep,
  recorded,
  type LiveStep,
} from "#lib/testing/record.ts";
import type { Vec3 } from "./camera.ts";
import {
  applyPose,
  drawnOld,
  drawnPose,
  localCamera,
  poseView,
} from "./live_pose.ts";
import { MassMarks } from "./mass_marks.ts";
import { SelectionOutline } from "./outline.ts";
import type { CraftScene } from "./sets.ts";
import { WaterPlane } from "./water.ts";

const IDENTITY = new Matrix4();
const NONE = new Float32Array(0);

/** The drawn objects of each part: the loft, the outlines and the lattice (when it came). */
function partObjects(view: ReturnType<typeof drawn>["view"]) {
  return [...view.parts].map(
    ([name, { loft, outlines, lattice }]) =>
      [name, [loft, outlines, ...(lattice ? [lattice] : [])]] as const,
  );
}

/** The rows of the arrays of one frame: the rotation by rows (3, 3) and the position. */
function arraysOf(frames: { rotation: Matrix4; position: Vec3 }[]) {
  const rotations = new Float32Array(frames.length * 9);
  const positions = new Float32Array(frames.length * 3);
  frames.forEach(({ rotation, position }, k) => {
    const e = rotation.elements; // column order
    for (let i = 0; i < 3; i += 1)
      for (let j = 0; j < 3; j += 1)
        rotations[9 * k + 3 * i + j] = e[4 * j + i];
    positions.set(position, 3 * k);
  });
  return { rotations, positions };
}

/** The motion of a revolute joint: a turn of `angle` about `axis` through `pivot`. */
function turn(axis: Vec3, pivot: Vec3, angle: number) {
  const rotation = new Matrix4().makeRotationAxis(
    new Vector3(...axis).normalize(),
    angle,
  );
  const p = new Vector3(...pivot);
  const moved = p.clone().applyMatrix4(rotation);
  return {
    rotation,
    position: [p.x - moved.x, p.y - moved.y, p.z - moved.z] as Vec3,
  };
}

/** The small craft turned about the joint `rake` by 0.3 rad, as the arrays of a pose. */
function smallTurned(scene: CraftScene) {
  const rake = scene.frames.find((f) => f.name === "rake")!;
  return arraysOf([
    { rotation: new Matrix4(), position: [0, 0, 0] },
    turn(rake.axis!, rake.pivot, 0.3),
  ]);
}

/** The drawn MiniPOC after the steps of `live_minipoc` up to `step`, played after `minipoc`. */
function liveAt(step: LiveStep) {
  return drawn("minipoc", recorded("live_minipoc", liveStep(step)));
}

/** The live state alone (no view) after the steps of `live_minipoc` up to `step`. */
function liveOf(step: LiveStep): LiveState {
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  sockets.made[0].open();
  sockets.made[0].play([
    ...recorded("minipoc"),
    ...recorded("live_minipoc", liveStep(step)),
  ]);
  return session.live;
}

test("each object of a part is a child of the group of its frame; with no pose each group is the identity and each world point is the point of the arrays (small and MiniPOC)", () => {
  for (const name of ["small", "minipoc"] as const) {
    const { scene, view, arrays } = drawn(name, madeLatticesOf(name));
    expect([...view.frames.keys()].sort()).toEqual(
      scene!.frames.map((f) => f.name).sort(),
    );
    for (const part of scene!.parts) {
      const objects = view.parts.get(part.name)!;
      const group = view.frames.get(part.frame)!;
      expect(group.parent).toBe(view.group);
      expect(objects.loft.parent).toBe(group);
      expect(objects.outlines.parent).toBe(group);
      if (objects.lattice) expect(objects.lattice.parent).toBe(group);
    }
    // no pose, then a pose with each frame at the identity
    for (const pose of [
      { frames: [], ...{ rotations: NONE, positions: NONE } },
      {
        frames: scene!.frames.map((f) => f.name),
        ...arraysOf(
          scene!.frames.map(() => ({
            rotation: new Matrix4(),
            position: [0, 0, 0],
          })),
        ),
      },
    ]) {
      applyPose(view, pose.frames, pose.rotations, pose.positions);
      arrays.updateMatrixWorld(true);
      for (const [, objects] of partObjects(view))
        for (const object of objects)
          expect(object.matrixWorld.equals(IDENTITY)).toBe(true);
      const point = new Vector3();
      for (const [, { loft }] of view.parts) {
        const at = loft.geometry.getAttribute("position");
        for (let k = 0; k < at.count; k += 53) {
          point.fromBufferAttribute(at, k).applyMatrix4(loft.matrixWorld);
          expect([point.x, point.y, point.z]).toEqual([
            at.getX(k),
            at.getY(k),
            at.getZ(k),
          ]);
        }
      }
    }
  }
});

test("applyPose with one turned frame moves only the objects of that frame; the matrix of its group is the arrays; a frame that the view has not is ignored", () => {
  const { scene, view, arrays } = drawn("small");
  const { rotations, positions } = smallTurned(scene!);
  expect(applyPose(view, ["body", "rake"], rotations, positions)).toBe(true);
  expect(applyPose(view, ["body", "rake"], rotations, positions)).toBe(false); // no change
  const rake = view.frames.get("rake")!;
  const e = rake.matrix.elements;
  for (let i = 0; i < 3; i += 1) {
    for (let j = 0; j < 3; j += 1)
      expect(e[4 * j + i]).toBe(rotations[9 + 3 * i + j]);
    expect(e[12 + i]).toBe(positions[3 + i]);
  }
  expect([e[3], e[7], e[11], e[15]]).toEqual([0, 0, 0, 1]);
  arrays.updateMatrixWorld(true);
  for (const part of scene!.parts) {
    const { loft } = view.parts.get(part.name)!;
    if (part.frame === "rake")
      expect(loft.matrixWorld.equals(rake.matrix)).toBe(true);
    else expect(loft.matrixWorld.equals(IDENTITY)).toBe(true);
  }
  // the pivot of the joint does not move
  const pivot = scene!.frames.find((f) => f.name === "rake")!.pivot;
  const moved = new Vector3(...pivot).applyMatrix4(rake.matrix);
  moved.toArray().forEach((v, k) => expect(v).toBeCloseTo(pivot[k], 6));
  // a frame name that the view has not: ignored; the frames of the view not named: identity
  expect(
    applyPose(
      view,
      ["ghost", "rake"],
      new Float32Array([...rotations.subarray(9), ...rotations.subarray(9)]),
      new Float32Array([1, 2, 3, ...positions.subarray(3)]),
    ),
  ).toBe(false);
  expect(view.frames.get("body")!.matrix.equals(IDENTITY)).toBe(true);
});

test("a real pose of the record: a point of the elevator lands where the core puts it; the pivot of its joint stays; the parts of the body do not move", () => {
  const { session, scene, view, arrays } = liveAt("running");
  const pose = drawnPose(session.live)!;
  expect(pose.message.step).toBe(608);
  expect(pose.message.angles["rake_stbd.angle"]).toBeCloseTo(0.0496338, 6);
  applyPose(
    view,
    pose.message.frames,
    pose.arrays.frame_rotations,
    pose.arrays.frame_positions,
  );
  arrays.updateMatrixWorld(true);
  const { loft } = view.parts.get("elevator_stbd")!;
  const at = loft.geometry.getAttribute("position");
  const point = new Vector3().fromBufferAttribute(at, 0);
  // the core (hs.export.frame_motion of vessels/minipoc/minipoc.py at the angles of this pose,
  // R @ x0 + p in float64, 2026-12-17): x0 = (0.065464, 0.237341, 0.278971)
  expect(point.toArray()).toEqual([
    expect.closeTo(0.065464, 6),
    expect.closeTo(0.237341, 6),
    expect.closeTo(0.278971, 6),
  ]);
  point.applyMatrix4(loft.matrixWorld);
  expect(point.x).toBeCloseTo(0.08261774274849251, 6);
  expect(point.y).toBeCloseTo(0.2373410016298294, 6);
  expect(point.z).toBeCloseTo(0.2794971004467997, 6);
  const frame = scene!.frames.find((f) => f.name === "rake_stbd")!;
  const pivot = new Vector3(...frame.pivot).applyMatrix4(
    view.frames.get("rake_stbd")!.matrix,
  );
  pivot.toArray().forEach((v, k) => expect(v).toBeCloseTo(frame.pivot[k], 6));
  expect(view.parts.get("front_foil")!.loft.matrixWorld.equals(IDENTITY)).toBe(
    true,
  );
});

test("no pose and a pose with no frames (match other or unknown) leave each group at the identity", () => {
  const { scene, view } = drawn("small");
  const { rotations, positions } = smallTurned(scene!);
  applyPose(view, ["body", "rake"], rotations, positions);
  expect(applyPose(view, [], NONE, NONE)).toBe(true);
  for (const group of view.frames.values())
    expect(group.matrix.equals(IDENTITY)).toBe(true);
  // the pose of a plant that flies another craft: no frames, the water still comes
  const { session, view: minipoc, marks } = liveAt("running");
  const pose = drawnPose(session.live)!;
  const other = {
    message: { ...pose.message, frames: [] },
    arrays: { ...pose.arrays, frame_rotations: NONE, frame_positions: NONE },
  };
  const water = new WaterPlane();
  water.fit(new Box3(new Vector3(-1, -1, -1), new Vector3(1, 1, 1)));
  water.show(true);
  poseView(
    { craft: minipoc, marks, mass: new MassMarks(), outline: null, water },
    other,
  );
  for (const group of minipoc.frames.values())
    expect(group.matrix.equals(IDENTITY)).toBe(true);
  expect(water.group.visible).toBe(true);
});

test("the view draws the pose in waiting, running, paused, faulted, stale and no tap with a held pose (12.5, ruling of the lead); not with no plant (8.2: as today) or with no pose", () => {
  const drawnIn: Record<string, boolean> = {};
  for (const step of LIVE_MINIPOC_STEPS) {
    drawnIn[step] = drawnPose(liveOf(step)) !== null;
  }
  expect(drawnIn).toEqual({
    "no plant": false,
    waiting: true,
    running: true,
    paused: true,
    "step 4": true,
    resumed: true,
    "running again": true,
    reset: true,
    "waiting in epoch 1": true,
    "running in epoch 1": true,
    stale: true,
    "no tap": true, // the held pose of the link that ended (12.5)
  });
  const at = (state: string) =>
    ({ pose: liveOf("running").pose, state, old: false }) as Pick<
      LiveState,
      "pose" | "state" | "old"
    >;
  expect(drawnPose(at("faulted"))).not.toBe(null);
  expect(drawnPose(at("no plant"))).toBe(null); // 8.2: as today, also with a held pose
  expect(drawnPose({ pose: null, state: "running" })).toBe(null);
  expect(drawnPose({ pose: null, state: "no tap" })).toBe(null); // no tap, no pose: as today
});

test("an old pose draws with less colour: stale, and no tap with a held pose; no tap with no pose and no plant are as today", () => {
  const old: Record<string, boolean> = {};
  for (const step of ["running", "paused", "stale", "no tap"] as const) {
    old[step] = drawnOld(liveOf(step));
  }
  expect(old).toEqual({
    running: false,
    paused: false,
    stale: true,
    "no tap": true,
  });
  expect(drawnOld({ pose: null, state: "no tap", old: false })).toBe(false);
  const pose = liveOf("running").pose;
  expect(drawnOld({ pose, state: "no plant", old: false })).toBe(false);
  // the link to the server is lost (final review P5; principle P9 of design 3.2): the pose that
  // the view draws is old in each state
  expect(drawnOld(liveOf("running"), true)).toBe(true);
  expect(drawnOld(liveOf("paused"), true)).toBe(true);
  expect(drawnOld({ pose: null, state: "running", old: false }, true)).toBe(
    false,
  );
});

test("poseView: the hinge lines, the flap marks, the marks of the frames, the mass marks and the outline of a selected part follow the frame of their thing; again after a new sync", () => {
  const { scene, view, marks } = drawn("small");
  const moved = {
    ...scene!,
    point_masses: [{ ...scene!.point_masses[0], frame: "rake" }],
  } as CraftScene;
  const mass = new MassMarks();
  mass.sync(moved, 2);
  const outline = new SelectionOutline();
  outline.set(new Set(["wing", "pod"]), view.parts);
  const water = new WaterPlane();
  const { rotations, positions } = smallTurned(scene!);
  const live = drawnPose(liveOf("running"))!;
  const pose = {
    message: { ...live.message, frames: ["body", "rake"] },
    arrays: {
      ...live.arrays,
      frame_rotations: rotations,
      frame_positions: positions,
    },
  };
  expect(poseView({ craft: view, marks, mass, outline, water }, pose)).toBe(
    true,
  );
  const rake = view.frames.get("rake")!.matrix;
  const at = (object: Object3D, matrix: Matrix4) =>
    expect(object.matrix.equals(matrix)).toBe(true);
  at(marks.hinges.get("wing")!, rake);
  at(
    marks.flaps.get(
      scene!.parts.find((p) => p.name === "wing")!.flaps[0].name,
    )!,
    rake,
  );
  at(marks.frames.get("rake")!, rake);
  at(marks.frames.get("body")!, IDENTITY);
  at(mass.objects.get("ballast")!.parent!, rake);
  at(mass.objects.get("radar")!.parent!, IDENTITY);
  const lines = outline.group.children;
  expect(lines.length).toBe(8); // a casing and a line of the stations and of the silhouette, two parts
  expect(lines.filter((l) => l.matrix.equals(rake)).length).toBe(4);
  expect(lines.filter((l) => l.matrix.equals(IDENTITY)).length).toBe(4);
  // the marks are made again (a new scene): the next poseView puts them in place again
  marks.sync({ ...scene! });
  at(marks.hinges.get("wing")!, IDENTITY);
  poseView({ craft: view, marks, mass, outline, water }, pose);
  at(marks.hinges.get("wing")!, rake);
  // no pose: all at the identity, the water hidden
  poseView({ craft: view, marks, mass, outline, water }, null);
  at(marks.hinges.get("wing")!, IDENTITY);
  at(mass.objects.get("ballast")!.parent!, IDENTITY);
  expect(lines.every((l) => l.matrix.equals(IDENTITY))).toBe(true);
  expect(water.group.visible).toBe(false);
});

test("the camera of a silhouette in the axes of a posed part: the eye and the direction moved back by the matrix of its frame", () => {
  const { rotation, position } = turn([0, 1, 0], [1, 0, 2], 0.4);
  const matrix = rotation.clone().setPosition(...position);
  const local = localCamera(
    { eye: [3, -2, 5], forward: [0, 0, 1], ortho: false },
    matrix,
  );
  const eye = new Vector3(...local.eye).applyMatrix4(matrix);
  expect(eye.toArray().map((v) => +v.toFixed(9))).toEqual([3, -2, 5]);
  const forward = new Vector3(...local.forward).transformDirection(matrix);
  expect(forward.toArray().map((v) => +v.toFixed(9))).toEqual([0, 0, 1]);
  expect(local.ortho).toBe(false);
});

test("a part on another frame with the same arrays (the frame is not in the digest) moves to the group of that frame; a frame that the scene drops goes when it holds nothing", () => {
  const { session, scene, view } = drawn("small", madeLatticesOf("small"));
  const wing = view.parts.get("wing")!;
  const moved = {
    ...scene!,
    frames: scene!.frames.filter((f) => f.name !== "rake"),
    parts: scene!.parts.map((p) => ({ ...p, frame: "body" })),
  } as CraftScene;
  expect(
    view.sync(moved, session.parts, session.lattices, session.references),
  ).toBe(true);
  expect(view.parts.get("wing")).toBe(wing); // the same objects
  const body = view.frames.get("body")!;
  expect(wing.loft.parent).toBe(body);
  expect(wing.outlines.parent).toBe(body);
  expect(wing.lattice!.parent).toBe(body);
  expect([...view.frames.keys()]).toEqual(["body"]);
});
