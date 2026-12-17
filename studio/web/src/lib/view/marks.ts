// The marks of the scene: for each frame its pivot as a point and, for a revolute joint, its axis
// as a line of 0.1 m through the pivot; for each part with flaps the hinge line of each flap, from
// the scene of the craft (sets.ts, `craftScene`); and for each flap its hinge line as a selected
// mark (the rule of theme.css: the selection colour on the selection casing; wider than a hinge,
// on a wider light casing), which shows when the flap is marked (a selected flap, or the
// actuator that drives it). The frames and the hinge lines are in body axes;
// the hinge lines are in a group of their own that the page puts in the group of the arrays. The
// marks are drawn over the lofts and the ghost (no depth test, drawn last): a pivot and a hinge are
// inside a part.
//
// A live pose moves the marks with their frames (`pose`, called by live_pose.ts): the mark of a
// frame has the matrix of that frame (the joint turns the frame about its own pivot and axis,
// so the motion of the frame keeps them: `FrameScene` of hydrosandbox.export.scene); the hinge
// lines of a part and the mark of each of its flaps have the matrix of the frame of the part.
//
// The pivot is a cross of three lines along x, y and z. The cross has the same size on the
// screen at each distance: `scalePivots` sets its scale from the view before each frame, so
// that each arm is PIVOT_PX CSS pixels long (both cameras). The width of each line is in
// pixels too (lines.ts). The axis line keeps its length of 0.1 m: it is a length of the craft.
import {
  Group,
  Vector3,
  type ColorRepresentation,
  type Matrix4,
  type Object3D,
} from "three/webgpu";
import type { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import type { SceneFrame, ScenePart } from "#lib/link/protocol.ts";
import { metresPerPixel, type Size, type ViewState } from "./camera.ts";
import { LineBatch, type LineStyleName } from "./lines.ts";
import { placeAt } from "./live_pose.ts";
import type { CraftScene } from "./sets.ts";

/** The length of the line of a joint axis, metres. */
export const AXIS_LENGTH_M = 0.1;
/** The length of each arm of the cross of a pivot on the screen, CSS pixels. */
export const PIVOT_PX = 14;
/** The draw order of the marks: after the lofts, the lines and the ghost. */
export const MARK_ORDER = 5;
/** The place of a pivot in body axes (one vector for each frame drawn: no new object). */
const pivotAt = new Vector3();
/** A cross of three lines of half length 1 along x, y and z, about the origin. */
const UNIT_CROSS = new Float32Array([
  -1, 0, 0, 1, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, -1, 0, 0, 1,
]);

/** The axis of a joint (the kind `joint` of the scene: a revolute joint), centred on the pivot,
 *  in the axes of the scene; none for another frame (a mount, the body). */
export function axisSegments(frame: SceneFrame): Float32Array {
  if (frame.kind !== "joint" || !frame.axis) return new Float32Array(0);
  const [x, y, z] = frame.pivot;
  const [hx, hy, hz] = frame.axis.map((v) => (v * AXIS_LENGTH_M) / 2);
  return new Float32Array([x - hx, y - hy, z - hz, x + hx, y + hy, z + hz]);
}

/** The segments of the hinge lines of the flaps of a part: hinge_a to hinge_b for each. */
export function hingeSegments(part: ScenePart): Float32Array {
  return new Float32Array(
    part.flaps.flatMap((flap) => [...flap.hinge_a, ...flap.hinge_b]),
  );
}

/** A batch of lines of a mark: drawn over the lofts and the ghost (no depth test, drawn last,
 *  at the draw order `order`). */
export function markLines(
  style: LineStyleName,
  colour: ColorRepresentation,
  order = MARK_ORDER,
): LineBatch {
  const batch = new LineBatch(style, colour);
  batch.material.depthTest = false;
  // in the transparent list (opacity stays 1): three.js draws the opaque list first, and the
  // render order sorts only inside a list; so the marks come after the ghost, not under it
  batch.material.transparent = true;
  batch.lines.renderOrder = order;
  return batch;
}

type FrameMark = { group: Group; cross: LineBatch; axis: LineBatch | null };
type FlapMark = { group: Group; casing: LineBatch; line: LineBatch };

/** The colours of the marks: the tokens `--frame-colour`, `--hinge-colour`,
 *  `--selection-colour` (`chosen`: the hinge line of a marked flap) and `--selection-casing`
 *  (`casing`: the light edge under it) of theme.css. */
export type MarkColours = {
  frame: ColorRepresentation;
  hinge: ColorRepresentation;
  chosen: ColorRepresentation;
  casing: ColorRepresentation;
};

export class SceneMarks {
  /** The marks of the frames, in the axes of the scene. The page adds the group to the root of
   *  the stage. */
  readonly group = new Group();
  /** The hinge lines, in body axes (the records of the parts of the craft): the page puts the
   *  group in the group of the arrays (drawing.ts). */
  readonly hingeGroup = new Group();
  private readonly frameMarks = new Map<string, FrameMark>();
  private readonly hingeLines = new Map<string, LineBatch>();
  private readonly flapMarks = new Map<string, FlapMark>();
  /** Each object that a pose moves, with the name of its frame. */
  private readonly framed: [string, Object3D][] = [];
  private scene: CraftScene | null = null;

  constructor(private readonly colours: MarkColours) {
    this.group.name = "marks";
    this.hingeGroup.name = "hinge lines";
  }

  /** The mark of each frame (its cross and its axis), by its name. */
  get frames(): ReadonlyMap<string, Group> {
    return new Map([...this.frameMarks].map(([k, v]) => [k, v.group]));
  }

  /** The hinge lines of each part with flaps, by the name of the part. */
  get hinges(): ReadonlyMap<string, LineSegments2> {
    return new Map([...this.hingeLines].map(([k, v]) => [k, v.lines]));
  }

  /** The hinge line of each flap as a selected mark (its casing, then its line), by the name
   *  of the flap. */
  get flaps(): ReadonlyMap<string, Group> {
    return new Map([...this.flapMarks].map(([k, v]) => [k, v.group]));
  }

  /** The cross of the pivot of the frame `name`, or undefined. */
  pivot(name: string): LineSegments2 | undefined {
    return this.frameMarks.get(name)?.cross.lines;
  }

  /** Make the marks of `scene` (null: none). True when the marks changed. */
  sync(scene: CraftScene | null): boolean {
    if (scene === this.scene) return false;
    this.clear();
    this.scene = scene;
    for (const frame of scene?.frames ?? []) {
      const group = new Group();
      group.name = `frame:${frame.name}`;
      const cross = this.batch("hinge", this.colours.frame, group); // 3 px lines
      cross.set(UNIT_CROSS);
      cross.lines.position.set(...frame.pivot);
      const segments = axisSegments(frame);
      let axis: LineBatch | null = null;
      if (segments.length > 0) {
        axis = this.batch("axis", this.colours.frame, group);
        axis.set(segments);
      }
      group.matrixAutoUpdate = false; // the matrix is the pose of the frame (`pose`)
      this.group.add(group);
      this.frameMarks.set(frame.name, { group, cross, axis });
      this.framed.push([frame.name, group]);
    }
    for (const part of scene?.parts ?? []) {
      if (part.flaps.length === 0) continue;
      const batch = this.batch("hinge", this.colours.hinge, this.hingeGroup);
      batch.set(hingeSegments(part));
      batch.lines.name = `${part.name}:hinges`;
      batch.lines.matrixAutoUpdate = false;
      this.hingeLines.set(part.name, batch);
      this.framed.push([part.frame, batch.lines]);
      for (const flap of part.flaps) {
        const group = new Group();
        group.name = `${flap.name}:hinge`;
        const segment = new Float32Array([...flap.hinge_a, ...flap.hinge_b]);
        const casing = markLines(
          "flap_casing",
          this.colours.casing,
          MARK_ORDER + 0.1,
        );
        const line = markLines("flap", this.colours.chosen, MARK_ORDER + 0.2);
        casing.set(segment);
        line.set(segment);
        group.add(casing.lines, line.lines);
        group.matrixAutoUpdate = false;
        this.hingeGroup.add(group);
        this.flapMarks.set(flap.name, { group, casing, line });
        this.framed.push([part.frame, group]);
      }
    }
    return true;
  }

  /** Put each mark in the place of its frame: `matrixOf(frame)` is the matrix of the frame
   *  (body axes), null for the identity. True when a mark moved. */
  pose(matrixOf: (frame: string) => Matrix4 | null): boolean {
    let moved = false;
    for (const [frame, object] of this.framed)
      moved = placeAt(object, matrixOf(frame)) || moved;
    return moved;
  }

  /** Scale each cross so that its arms are PIVOT_PX pixels long in `view` on a window of
   *  `window` CSS pixels. A pivot is in body axes (moved by the matrix of its frame); the view
   *  point is (x, -y, -z). */
  scalePivots(view: ViewState, window: Size): void {
    for (const { group, cross } of this.frameMarks.values()) {
      const p = pivotAt.copy(cross.lines.position).applyMatrix4(group.matrix);
      const metres = metresPerPixel([p.x, -p.y, -p.z], view, window);
      cross.lines.scale.setScalar(Math.max(metres * PIVOT_PX, 1e-6));
      cross.lines.updateMatrix();
    }
  }

  dispose(): void {
    this.clear();
    this.scene = null;
  }

  private batch(
    style: LineStyleName,
    colour: ColorRepresentation,
    parent: Group,
  ): LineBatch {
    const batch = markLines(style, colour);
    parent.add(batch.lines);
    return batch;
  }

  private clear(): void {
    for (const { group, cross, axis } of this.frameMarks.values()) {
      cross.dispose();
      axis?.dispose();
      group.removeFromParent();
    }
    for (const batch of this.hingeLines.values()) batch.dispose();
    for (const { group, casing, line } of this.flapMarks.values()) {
      casing.dispose();
      line.dispose();
      group.removeFromParent();
    }
    this.frameMarks.clear();
    this.hingeLines.clear();
    this.flapMarks.clear();
    this.framed.length = 0;
  }
}
