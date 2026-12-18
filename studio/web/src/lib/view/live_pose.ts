// The live pose in the view (design 8.3 of the live desk, P3 and P9 of 3.2): the view stays in
// body axes, the craft stays at its place, the frames move by the matrices of the tap, and the
// calm-water plane is drawn where the tap says. The page computes no pose, no joint rule and no
// sea: each matrix and the plane come from the core through `live_pose` (12.4).
//
// The frame mathematics. The arrays of the scene are in body axes at zero joint angles
// (`hs.export.scene`). `live_pose` gives, for each frame, the motion of `FrameTree.motion` at
// the angles of the plant: a point x0 of a thing of that frame moves to x = R x0 + p (body
// axes). So the group of the frame (craft.ts) has the matrix [R p; 0 1] and each object in it
// keeps the identity: with R = I and p = 0 each world point is the point of the arrays. The
// arrays: `frame_rotations` f4 (n, 3, 3) in row order (R[i][j] at 9 k + 3 i + j) and
// `frame_positions` f4 (n, 3), in the order of `frames`. `Matrix4.set` takes its numbers in
// row order too. A motion is from the place at zero joint angles, in body axes: it is not
// relative to the parent frame, so the frame groups are side by side.
//
// The frame loop (6.3): the page draws the newest pose at each animation frame, with no
// interpolation. A new pose asks for one frame (drawing.ts); the pose is applied just before
// that frame, only when it is not the pose applied last. Idle: no work. No new object for a
// pose: the matrices are set in place.
//
// What the view draws, by the state of the link (8.2, column "The view"): the live pose in
// waiting (the pose at step 0), running, paused, faulted and stale. With no tap the view draws
// the pose that the server keeps of the link that ended (12.5, "the page marks it", P9; a ruling
// of the lead: the 8.2 cell "as today" is an open point for the owner); with no tap and no held
// pose, and with no plant, the view is as today (zero joint angles, no water). An old pose
// (stale, and the held pose of no tap: `LiveState.old`) has less colour:
// the filter of an old picture on the canvas (the page, `--old-saturation`), as the last good
// picture while a later picture has an error.
//
// `match: "other"` or `"unknown"`: the pose has no frames, so each group stays at the identity
// (the parts do not move: 8.2); the water plane still shows.
import { Matrix4, type Object3D } from "three/webgpu";
import type { LivePose, LiveState } from "#lib/live/state.svelte.ts";
import type { Vec3 } from "./camera.ts";
import type { CraftView } from "./craft.ts";
import type { MassMarks } from "./mass_marks.ts";
import type { SceneMarks } from "./marks.ts";
import type { SelectionOutline } from "./outline.ts";
import type { WaterPlane } from "./water.ts";

const IDENTITY = Object.freeze(new Matrix4());
const NO_ARRAY = new Float32Array(0);
/** The matrix of one frame of a pose, made in place (no new object for a pose). */
const moved = new Matrix4();

/** The states of the link in which the view draws the live pose (8.2). */
const POSED_STATES: ReadonlySet<string> = new Set([
  "waiting",
  "running",
  "paused",
  "faulted",
  "stale",
  "no tap", // the held pose of the link that ended (12.5)
]);

/** The pose that the view draws (8.2, 12.5): the newest pose in waiting, running, paused,
 *  faulted, stale and no tap (the held pose); null with no plant or with no pose (the view is
 *  as today). */
export function drawnPose(
  live: Pick<LiveState, "pose" | "state">,
): LivePose | null {
  return live.pose !== null && POSED_STATES.has(live.state) ? live.pose : null;
}

/** True when the view draws an old pose (stale, the held pose of no tap, or any pose while the
 *  link to the server is lost, `lost`; P9 of design 3.2): the view has less colour. A pose that
 *  the view does not draw is not old in the view. */
export function drawnOld(
  live: Pick<LiveState, "pose" | "state" | "old">,
  lost = false,
): boolean {
  return (live.old || lost) && drawnPose(live) !== null;
}

/** Give `object` the matrix `matrix` (null: the identity) and no other transform. True when
 *  its matrix changed. */
export function placeAt(object: Object3D, matrix: Matrix4 | null): boolean {
  const to = matrix ?? IDENTITY;
  object.matrixAutoUpdate = false;
  if (object.matrix.equals(to)) return false;
  object.matrix.copy(to);
  object.matrixWorldNeedsUpdate = true;
  return true;
}

/**
 * Set the matrix of each frame group of `craft` to the motion of its frame in the pose: the
 * rotation `rotations[k]` (row order) and the position `positions[k]` of the name `frames[k]`.
 * A frame name that the view does not have is ignored; a frame of the view that the pose does
 * not name is at the identity (no pose: `frames` empty). True when a matrix changed.
 */
export function applyPose(
  craft: Pick<CraftView, "frames">,
  frames: readonly string[],
  rotations: Float32Array,
  positions: Float32Array,
): boolean {
  let changed = false;
  for (const [name, group] of craft.frames) {
    const k = frames.indexOf(name);
    if (
      k < 0 ||
      rotations.length < 9 * (k + 1) ||
      positions.length < 3 * (k + 1)
    ) {
      changed = placeAt(group, null) || changed;
      continue;
    }
    const r = 9 * k;
    const p = 3 * k;
    moved.set(
      rotations[r],
      rotations[r + 1],
      rotations[r + 2],
      positions[p],
      rotations[r + 3],
      rotations[r + 4],
      rotations[r + 5],
      positions[p + 1],
      rotations[r + 6],
      rotations[r + 7],
      rotations[r + 8],
      positions[p + 2],
      0,
      0,
      0,
      1,
    );
    changed = placeAt(group, moved) || changed;
  }
  return changed;
}

/** The parts of the view that a pose moves. */
export type PosedView = {
  craft: CraftView;
  marks: Pick<SceneMarks, "pose">;
  mass: Pick<MassMarks, "pose">;
  outline: Pick<SelectionOutline, "pose"> | null;
  water: Pick<WaterPlane, "place">;
};

/** Apply `pose` (null: no pose) to the view: the frame groups of the craft, then the marks of
 *  the frames and of the flaps, the mass marks and the outline of the selection (they follow
 *  the frame groups), and the water plane. Also after a sync that made marks again: they come
 *  at the identity. True when something moved. */
export function poseView(view: PosedView, pose: LivePose | null): boolean {
  const { craft } = view;
  let changed =
    pose === null
      ? applyPose(craft, [], NO_ARRAY, NO_ARRAY)
      : applyPose(
          craft,
          pose.message.frames,
          pose.arrays.frame_rotations,
          pose.arrays.frame_positions,
        );
  changed = view.marks.pose(craft.matrixOf) || changed;
  changed = view.mass.pose(craft.matrixOf) || changed;
  changed = (view.outline?.pose() ?? false) || changed;
  changed = view.water.place(pose?.message.water ?? null) || changed;
  return changed;
}

/** A camera of a silhouette (outline.ts) in the axes of a part at zero joint angles, from the
 *  camera in body axes and the matrix of the frame of the part: the eye moved back by the
 *  inverse of the matrix, the direction turned back by its rotation. */
export function localCamera(
  camera: { eye: Vec3; forward: Vec3; ortho: boolean },
  matrix: Matrix4,
): { eye: Vec3; forward: Vec3; ortho: boolean } {
  const e = matrix.elements; // column order: R[i][j] = e[4 j + i], p[i] = e[12 + i]
  const d = [0, 1, 2].map((i) => camera.eye[i] - e[12 + i]);
  const back = (v: readonly number[]): Vec3 => [
    e[0] * v[0] + e[1] * v[1] + e[2] * v[2],
    e[4] * v[0] + e[5] * v[1] + e[6] * v[2],
    e[8] * v[0] + e[9] * v[1] + e[10] * v[2],
  ];
  return { eye: back(d), forward: back(camera.forward), ortho: camera.ortho };
}
