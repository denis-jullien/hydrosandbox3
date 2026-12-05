// The first form of this file came from another repository, fcs-webgui (its file
// src/lib/vessel/vortexLines.ts at commit 95c7625; that file is not in this repository). Its
// styles are made general here: lattice, outline, axis, body_axis, hinge, selection, casing,
// mark, mark_casing, flap, flap_casing, grid.
//
// Wide lines: the line primitive of WebGPU is 1 px wide, so a batch is a LineSegments2 of
// three.js with a Line2NodeMaterial, instanced: one draw for each batch, whatever the number of
// segments. The buffers are written in place and grow (doubled) only when a batch gets more
// segments than they hold. One colour for each batch. A faded batch (the grid, grid.ts) is
// transparent: its alpha goes to 0 with the distance of each drawn point from the origin of its
// object, and with the angle between the line of sight to the point and the plane z = 0 of its
// object (`PlaneFade`), in the fragment stage.

import {
  Box3,
  Color,
  Sphere,
  InstancedInterleavedBuffer,
  InterleavedBufferAttribute,
  Line2NodeMaterial,
  NormalBlending,
  type ColorRepresentation,
} from "three/webgpu";
import {
  abs,
  attribute,
  cameraProjectionMatrix,
  clamp,
  diffuseColor,
  dot,
  float,
  materialOpacity,
  mix,
  modelViewMatrix,
  normalize,
  positionGeometry,
  uniform,
  varying,
  vec3,
  vec4,
} from "three/tsl";
import { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";

export type LineStyleName =
  | "lattice"
  | "outline"
  | "axis"
  | "body_axis"
  | "hinge"
  | "selection"
  | "casing"
  | "mark"
  | "mark_casing"
  | "flap"
  | "flap_casing"
  | "grid";

/** The width (CSS pixels) and the opacity of each style of line. */
export const LINE_STYLES: Record<
  LineStyleName,
  { width: number; opacity: number }
> = {
  lattice: { width: 1, opacity: 0.8 },
  outline: { width: 1.5, opacity: 1 },
  axis: { width: 2, opacity: 1 },
  body_axis: { width: 1.5, opacity: 1 }, // an axis line of the body from the origin (grid.ts)
  hinge: { width: 3, opacity: 1 },
  selection: { width: 3, opacity: 1 }, // the outline of a selected part
  casing: { width: 5, opacity: 1 }, // the white edge under the outline of a selected part
  mark: { width: 1.5, opacity: 1 }, // a thin line of a mass mark (mass_marks.ts)
  mark_casing: { width: 3, opacity: 1 }, // the light edge under a thin line of a mass mark
  flap: { width: 5, opacity: 1 }, // the hinge of a selected flap (marks.ts): wider than a hinge
  flap_casing: { width: 9, opacity: 1 }, // the light edge under the hinge of a selected flap
  grid: { width: 1, opacity: 1 }, // a line of the grid (grid.ts): its alpha is a token
};

/** Line2NodeMaterial whose transparency is plain alpha blending: the transparent path of three.js
 *  blends against a mip-mapped copy of the whole opaque frame (a full-screen copy each frame). */
class BlendedLineMaterial extends Line2NodeMaterial {
  override setupDiffuseColor(builder: unknown): void {
    const transparent = this.transparent;
    this.transparent = false;
    try {
      (
        Line2NodeMaterial.prototype as unknown as {
          setupDiffuseColor(b: unknown): void;
        }
      ).setupDiffuseColor.call(this, builder);
    } finally {
      this.transparent = transparent;
    }
  }
}

/** The fade of a faded batch, two factors of the opacity of the material.
 *  - The distance: 1 up to the distance `from` (metres, in the axes of the object) from the
 *    origin of the object, 0 from the distance `to`, and a straight line between.
 *  - The line of sight: the batch lies on the plane z = 0 of its object. With the sine `s` of
 *    the angle between that plane and the line from the camera to the drawn point (with an
 *    orthographic camera: the view direction), the factor is 0 up to `sightLow`, 1 from
 *    `sightHigh`, and a straight line in `s` between. The values at the start (-1 and 0) give
 *    the factor 1 for each angle.
 *  The values are uniforms: a change needs no new shader. */
export class PlaneFade {
  readonly from = uniform(0);
  readonly to = uniform(1);
  readonly sightLow = uniform(-1);
  readonly sightHigh = uniform(0);
}

/**
 * The place of a vertex of a wide line along its segment: 0 at the start, 1 at the end. The
 * material of three.js (Line2NodeMaterial, `mvpLine`) moves an end that is behind the camera to
 * the near plane; here the same rule gives that vertex the place of the moved end, so the place
 * is right in the visible part. The rule of three.js 0.187: with a perspective camera, a
 * segment with its start in front (view z < 0) and its end behind (view z > 0) gets its end at
 * `trimSegmentAlpha(start, end)`; the other way, its start at `trimSegmentAlpha(end, start)`
 * from the end. The quad of a segment has y < 0.5 at its start (LineSegmentsGeometry). The
 * varying is perspective correct: it follows the length in 3-D. The unit test lines.test.ts
 * reads that code in the file of three.js that the page imports and fails when it changes.
 */
/** The element (column, row) of the projection matrix of the camera, as a float node. (The node
 *  method `element` of a matrix has no type in @types/three 0.187.) */
const projection = (column: number, row: number) =>
  (
    cameraProjectionMatrix as unknown as {
      element(i: number): { element(i: number): ReturnType<typeof float> };
    }
  )
    .element(column)
    .element(row);

const placeAlong = varying(
  (() => {
    const start = modelViewMatrix.mul(
      vec4(attribute("instanceStart", "vec3"), 1),
    );
    const end = modelViewMatrix.mul(vec4(attribute("instanceEnd", "vec3"), 1));
    const a = projection(2, 2);
    const b = projection(3, 2);
    const nearZ = a
      .greaterThan(0)
      .select(b.negate().div(a.add(1)), b.mul(-0.5).div(a));
    const perspective = projection(2, 3).equal(-1);
    const endMoved = perspective
      .and(start.z.lessThan(0))
      .and(end.z.greaterThan(0));
    const startMoved = perspective
      .and(end.z.lessThan(0))
      .and(start.z.greaterThanEqual(0));
    const atEnd = nearZ.sub(start.z).div(end.z.sub(start.z));
    const atStart = float(1).sub(nearZ.sub(end.z).div(start.z.sub(end.z)));
    return positionGeometry.y
      .lessThan(0.5)
      .select(
        startMoved.select(atStart, float(0)),
        endMoved.select(atEnd, float(1)),
      );
  })(),
  "v_placeAlong",
);

/** The material of a faded batch: transparent (alpha blending, no depth write), its alpha times
 *  the two factors of `PlaneFade` for the place of each fragment (the start and the end of its
 *  segment, mixed by `placeAlong`). */
class FadedLineMaterial extends BlendedLineMaterial {
  fade = new PlaneFade();

  constructor(parameters: ConstructorParameters<typeof Line2NodeMaterial>[0]) {
    super(parameters);
    this.transparent = true;
    this.depthWrite = false;
    // Line2NodeMaterial sets NoBlending: the alpha would go into the canvas, not into the mix
    this.blending = NormalBlending;
    // no alpha to coverage: the alpha of a round cap is not used two times
    this.alphaToCoverage = false;
  }

  override setupDiffuseColor(builder: unknown): void {
    super.setupDiffuseColor(builder);
    const place = mix(
      attribute("instanceStart", "vec3"),
      attribute("instanceEnd", "vec3"),
      clamp(placeAlong, 0, 1),
    );
    const { from, to, sightLow, sightHigh } = this.fade;
    const fade = clamp(to.sub(place.length()).div(to.sub(from)), 0, 1);
    // the sine of the angle between the line of sight and the plane z = 0 of the object: the
    // cosine of the angle between the line of sight and the normal of the plane, in view axes
    const normal = normalize(modelViewMatrix.mul(vec4(0, 0, 1, 0)).xyz);
    const sight = projection(2, 3)
      .equal(-1)
      .select(
        normalize(modelViewMatrix.mul(vec4(place, 1)).xyz),
        vec3(0, 0, -1),
      );
    const sine = abs(dot(sight, normal));
    const flat = clamp(sine.sub(sightLow).div(sightHigh.sub(sightLow)), 0, 1);
    // the opacity again: the base setup ran with `transparent` off (BlendedLineMaterial), and
    // with normal blending three.js then takes the material as opaque and sets the alpha to 1
    diffuseColor.a.mulAssign(materialOpacity.mul(fade).mul(flat));
  }
}

/** A batch of line segments of one style and one colour. A batch made with a `PlaneFade` is
 *  faded by it. */
export class LineBatch {
  readonly lines: LineSegments2;
  readonly geometry = new LineSegmentsGeometry();
  readonly material: Line2NodeMaterial;
  private capacity = 0;

  constructor(
    style: LineStyleName,
    colour: ColorRepresentation,
    fade?: PlaneFade,
  ) {
    const s = LINE_STYLES[style];
    const Material = fade ? FadedLineMaterial : BlendedLineMaterial;
    this.material = new Material({
      linewidth: s.width,
      color: new Color(colour),
      transparent: s.opacity < 1,
      opacity: s.opacity,
      depthWrite: s.opacity >= 1,
    });
    if (fade && this.material instanceof FadedLineMaterial)
      this.material.fade = fade;
    this.lines = new LineSegments2(this.geometry, this.material);
    this.lines.name = style;
    this.lines.renderOrder = s.opacity < 1 ? 2 : 1;
    this.allocate(64);
    this.set(new Float32Array(0));
  }

  private allocate(capacity: number): void {
    const positions = new InstancedInterleavedBuffer(
      new Float32Array(capacity * 6),
      6,
      1,
    );
    this.geometry.setAttribute(
      "instanceStart",
      new InterleavedBufferAttribute(positions, 3, 0),
    );
    this.geometry.setAttribute(
      "instanceEnd",
      new InterleavedBufferAttribute(positions, 3, 3),
    );
    this.capacity = capacity;
  }

  /** The segments: six numbers for each (start x, y, z, end x, y, z), in body axes. */
  set(segments: Float32Array): void {
    const count = segments.length / 6;
    if (count > this.capacity) {
      let capacity = this.capacity;
      while (capacity < count) capacity *= 2;
      this.allocate(capacity);
    }
    const start = this.geometry.getAttribute(
      "instanceStart",
    ) as InterleavedBufferAttribute;
    const positions = start.data as InstancedInterleavedBuffer;
    (positions.array as Float32Array).set(segments);
    positions.addUpdateRange(0, count * 6);
    positions.needsUpdate = true;
    this.geometry.instanceCount = count;
    // the bounds of the segments only: the buffer can hold more (zeros)
    const box = new Box3().setFromArray(segments);
    this.geometry.boundingBox = box;
    this.geometry.boundingSphere = box.getBoundingSphere(new Sphere());
    this.lines.visible = count > 0;
  }

  /** Give the lines the width of `style` and the colour `colour` (a mark that is selected:
   *  mass_marks.ts). The two styles must have the same opacity. True when something changed. */
  restyle(style: LineStyleName, colour: ColorRepresentation): boolean {
    const width = LINE_STYLES[style].width;
    const next = new Color(colour);
    if (this.material.linewidth === width && this.material.color.equals(next))
      return false;
    this.material.linewidth = width;
    this.material.color.copy(next);
    return true;
  }

  dispose(): void {
    this.lines.removeFromParent();
    this.geometry.dispose();
    this.material.dispose();
  }
}
