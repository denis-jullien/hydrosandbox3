import { expect, test } from "vitest";
import {
  BufferAttribute,
  BufferGeometry,
  Group,
  Mesh,
  MeshStandardNodeMaterial,
  DoubleSide,
  Ray,
  Vector3,
} from "three/webgpu";
import {
  BODY,
  type ReferenceRead,
  type SceneMessage,
} from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  buildTree,
  hoverText,
  nearest,
  pointText,
  type Shown,
} from "./pick.ts";
import { RING_PICK_PX } from "./mark_pick.ts";
import { ballRadius } from "./mark_shapes.ts";
import { CG_DISC_PX, MassMarks } from "./mass_marks.ts";
import { referenceObjects, type ReferenceMeshes } from "./references.ts";
import { shownOf } from "./show.ts";
import { craftScene } from "./tab_scene.ts";

/** No name on the screen of the tab: the names of the keys. */
const NONE: ReadonlyMap<string, string> = new Map();
import { drawn, tabOf } from "#lib/testing/drawn.ts";
import { Pointed } from "#lib/state/pointed.svelte.ts";
import { Selection } from "#lib/state/selection.svelte.ts";

/** A unit square (two triangles) at body height `z`, from (0, 0) to (1, 1) in x and y. */
function square(z: number): number[] {
  return [0, 0, z, 1, 0, z, 1, 1, z, 0, 1, z];
}
const SQUARE_TRIANGLES = [0, 1, 2, 0, 2, 3];

/** The root of the stage: half a turn about x (body axes to view axes). */
function root(): Group {
  const group = new Group();
  group.rotation.x = Math.PI;
  return group;
}

function loft(z: number): {
  loft: Mesh<BufferGeometry, MeshStandardNodeMaterial>;
} {
  const geometry = new BufferGeometry();
  geometry.setAttribute(
    "position",
    new BufferAttribute(new Float32Array(square(z)), 3),
  );
  geometry.setIndex(new BufferAttribute(new Uint32Array(SQUARE_TRIANGLES), 1));
  geometry.computeBoundingSphere();
  const mesh = new Mesh(
    geometry,
    new MeshStandardNodeMaterial({ side: DoubleSide }),
  );
  return { loft: mesh };
}

/** A reference with two groups: `near` (a square at body z = 0.3) and `far` (at z = 0.6). */
function hull(): ReferenceMeshes {
  const message = {
    name: "hull",
    file: "hull.step",
    hash: "h",
    deflection_m: 0.001,
    notes: [],
    groups: [
      {
        name: "near",
        layer: [],
        colour: null,
        visible: true,
        first: 0,
        count: 2,
      },
      {
        name: "far",
        layer: [],
        colour: null,
        visible: true,
        first: 2,
        count: 2,
      },
    ],
  } as unknown as ReferenceRead;
  const points = new Float32Array([...square(0.3), ...square(0.6)]);
  const triangles = new Uint32Array([
    ...SQUARE_TRIANGLES,
    ...SQUARE_TRIANGLES.map((k) => k + 4),
  ]);
  return referenceObjects(message, { points, triangles });
}

/** A ray from above the craft (body z = -1, view z = +1) down along -z of the view, through the
 *  body point (0.4, 0.7). */
function rayFromAbove(): Ray {
  return new Ray(new Vector3(0.4, -0.7, 1), new Vector3(0, 0, -1));
}

const ALL: Shown = { mass: () => true, loft: () => true, group: () => true };

function stage(withTrees: boolean) {
  const r = root();
  const parts = new Map([
    ["upper", loft(0.2)],
    ["lower", loft(0.5)],
  ]);
  const references = new Map([["hull", hull()]]);
  for (const { loft } of parts.values()) r.add(loft);
  for (const meshes of references.values())
    for (const mesh of meshes.values()) r.add(mesh);
  if (withTrees) {
    for (const { loft } of parts.values()) buildTree(loft.geometry);
    buildTree(references.get("hull")!.get("near")!.geometry);
    expect(parts.get("upper")!.loft.geometry.boundsTree).toBeDefined();
    expect(
      references.get("hull")!.get("far")!.geometry.boundsTree,
    ).toBeDefined();
  }
  r.updateMatrixWorld(true);
  return { parts, references };
}

for (const withTrees of [false, true]) {
  const how = withTrees ? "with the search trees" : "with no search tree";

  test(`a ray along -z of the view through a part gives that part and the point in body axes (${how})`, () => {
    const { parts } = stage(withTrees);
    const hit = nearest(rayFromAbove(), parts, new Map(), ALL);
    expect(hit?.kind).toBe("part");
    expect(hit?.name).toBe("upper");
    expect(hit!.point[0]).toBeCloseTo(0.4, 6);
    expect(hit!.point[1]).toBeCloseTo(0.7, 6);
    expect(Math.abs(hit!.point[2] - 0.2)).toBeLessThan(1e-6); // body z, not view z (-0.2)
  });

  test(`a hidden part is not picked; the thing behind it is (${how})`, () => {
    const { parts, references } = stage(withTrees);
    // upper (0.2) hidden: lower (0.5) is the shown part behind it
    const noUpper: Shown = {
      mass: () => true,
      loft: (p) => p !== "upper",
      group: () => true,
    };
    const hit = nearest(rayFromAbove(), parts, references, noUpper);
    expect(hit).toMatchObject({ kind: "part", name: "lower" });
    expect(hit!.point[2]).toBeCloseTo(0.5, 6);
    // each loft hidden: the reference
    const noLoft: Shown = {
      mass: () => true,
      loft: () => false,
      group: () => true,
    };
    expect(nearest(rayFromAbove(), parts, references, noLoft)).toMatchObject({
      kind: "reference",
      name: "hull",
      group: "near",
    });
    const nothing: Shown = {
      mass: () => true,
      loft: () => false,
      group: () => false,
    };
    expect(nearest(rayFromAbove(), parts, references, nothing)).toBeNull();
  });

  test(`a pick on a reference gives the name of its group; a hidden group lets the ray through (${how})`, () => {
    const { references } = stage(withTrees);
    expect(nearest(rayFromAbove(), new Map(), references, ALL)).toMatchObject({
      kind: "reference",
      name: "hull",
      group: "near",
    });
    const noNear: Shown = {
      mass: () => true,
      loft: () => true,
      group: (_, g) => g !== "near",
    };
    const hit = nearest(rayFromAbove(), new Map(), references, noNear);
    expect(hit).toMatchObject({
      kind: "reference",
      name: "hull",
      group: "far",
    });
    expect(hit!.point[2]).toBeCloseTo(0.6, 6);
  });

  test(`a shown part under the cursor wins over a reference at any depth; between parts the nearer wins (${how})`, () => {
    const { parts, references } = stage(withTrees);
    // upper (0.2) is in front of the hull (0.3) and of lower (0.5)
    expect(nearest(rayFromAbove(), parts, references, ALL)?.name).toBe("upper");
    // upper hidden: the hull (0.3) is in front of lower (0.5), and lower wins
    const noUpper: Shown = {
      mass: () => true,
      loft: (p) => p !== "upper",
      group: () => true,
    };
    expect(nearest(rayFromAbove(), parts, references, noUpper)?.name).toBe(
      "lower",
    );
    // no part on the ray: the reference
    expect(nearest(rayFromAbove(), new Map(), references, ALL)?.kind).toBe(
      "reference",
    );
  });

  test(`a hover takes a reference only when it has its search tree; a part always (${how})`, () => {
    const { parts, references } = stage(withTrees);
    const noLoft: Shown = {
      mass: () => true,
      loft: () => false,
      group: () => true,
    };
    const hover = nearest(rayFromAbove(), parts, references, noLoft, "hover");
    if (withTrees)
      expect(hover).toMatchObject({ kind: "reference", group: "near" });
    else expect(hover).toBeNull(); // no raycast over each triangle at each frame
    // a click takes the reference with or without the tree
    expect(
      nearest(rayFromAbove(), parts, references, noLoft, "click"),
    ).toMatchObject({ kind: "reference", group: "near" });
    expect(nearest(rayFromAbove(), parts, references, ALL, "hover")?.name).toBe(
      "upper",
    );
  });
}

test("a ray that misses each thing gives null", () => {
  const { parts, references } = stage(true);
  const away = new Ray(new Vector3(5, 5, 1), new Vector3(0, 0, -1));
  expect(nearest(away, parts, references, ALL)).toBeNull();
});

test("the text of a pick on a reference: its group and the point, 3 decimals, in body axes", () => {
  const hit = {
    kind: "reference" as const,
    name: "lifting_surfaces",
    group: "StrutPort",
    point: [0.94812, -0.37249, 0.2880001] as const,
  };
  expect(pointText(hit, "body axes")).toBe(
    "lifting_surfaces: StrutPort at (0.948, -0.372, 0.288) m body axes",
  );
  expect(pointText(hit, "axes of the piece")).toBe(
    "lifting_surfaces: StrutPort at (0.948, -0.372, 0.288) m axes of the piece",
  );
  const zero = {
    ...hit,
    name: "r",
    group: "g",
    point: [-0.0001, 0, 1] as const,
  };
  expect(pointText(zero, "body axes")).toBe(
    "r: g at (0.000, 0.000, 1.000) m body axes",
  );
});

test("the text of a hover: the final name of a part, or the reference and its group", () => {
  expect(
    hoverText({ kind: "part", name: "rudder_port", point: [0, 0, 0] }, NONE),
  ).toBe("rudder_port");
  expect(
    hoverText(
      {
        kind: "reference",
        name: "hull",
        group: "Deck",
        point: [0, 0, 0],
      },
      NONE,
    ),
  ).toBe("hull: Deck");
});

test("a click on a part that only the selection draws hits it and keeps the selection", () => {
  const { session, view, layers, apply } = drawn();
  layers.set("loft", false);
  const selection = new Selection();
  selection.select(["rudder_port"], "tree");
  apply([...selection.things]);
  const loft = view.parts.get("rudder_port")!.loft;
  expect(loft.visible).toBe(true);
  // a ray along +y of the body through the middle of the rudder, from its port side
  loft.geometry.computeBoundingBox();
  const centre = loft.geometry.boundingBox!.getCenter(new Vector3());
  const ray = new Ray(
    new Vector3(centre.x, centre.y - 10, centre.z),
    new Vector3(0, 1, 0),
  );
  const shown = shownOf(tabOf(session.scene), layers, {}, selection.things);
  const hit = nearest(ray, view.parts, view.references, shown);
  expect(hit?.kind).toBe("part");
  expect(hit?.name).toBe("rudder_port");
  const pointed = new Pointed();
  pointed.click(hit, selection, "body axes");
  expect(selection.things).toEqual(["rudder_port"]);
  // with the rule of the layers alone the rudder is not picked
  const missed = nearest(
    ray,
    view.parts,
    view.references,
    shownOf(tabOf(session.scene), layers),
  );
  expect(missed?.kind === "part" && missed.name === "rudder_port").toBe(false);
});

test("the box of a selected reference that only the selection draws stays", () => {
  const { session, layers } = drawn();
  layers.setReference("planform", false);
  const pointed = new Pointed();
  pointed.box = {
    text: "t",
    title: "t",
    point: [0, 0, 0],
    reference: "planform",
    group: "front_foil_planform",
  };
  pointed.keepShown(
    shownOf(tabOf(session.scene), layers, {}, ["references.planform"]),
  );
  expect(pointed.box).not.toBe(null);
  pointed.keepShown(shownOf(tabOf(session.scene), layers));
  expect(pointed.box).toBe(null);
});

test("a shown mark on the ray wins over a part at any depth; between marks the nearest wins; a hidden mark is not picked", () => {
  const { parts, references } = stage(true);
  // two balls on the ray from above: one over the upper part (body z 0.1), one between the
  // two parts (body z 0.35); the frame of the marks is under the turned root
  const frame = new Group();
  root().add(frame);
  frame.parent!.updateMatrixWorld(true);
  const ball = (z: number) => ({
    frame,
    shapes: [
      { kind: "ball" as const, centre: [0.4, 0.7, z] as const, radius: 0.05 },
    ],
  });
  const marks = {
    picks: new Map([
      ["high", ball(0.1)],
      ["low", ball(0.35)],
    ]),
    pixel_m: () => 0.001,
  };
  const hit = nearest(rayFromAbove(), parts, references, ALL, "click", marks);
  expect(hit).toMatchObject({ kind: "mark", name: "high" });
  expect(hit!.point[2]).toBeCloseTo(0.05, 6); // the near side, body axes
  // the high mark hidden: the low mark behind the upper part (0.2) wins (it is drawn over it)
  const noHigh: Shown = { ...ALL, mass: (key) => key !== "high" };
  expect(
    nearest(rayFromAbove(), parts, references, noHigh, "click", marks),
  ).toMatchObject({ kind: "mark", name: "low" });
  // the hover has the same rule
  expect(
    nearest(rayFromAbove(), parts, references, noHigh, "hover", marks),
  ).toMatchObject({ kind: "mark", name: "low" });
  // each mark hidden: the part
  const noMark: Shown = { ...ALL, mass: () => false };
  expect(
    nearest(rayFromAbove(), parts, references, noMark, "click", marks),
  ).toMatchObject({ kind: "part", name: "upper" });
  // a mark wins over a reference at any depth too
  const onlyLow: Shown = { ...noHigh, loft: () => false };
  expect(
    nearest(rayFromAbove(), parts, references, onlyLow, "click", marks),
  ).toMatchObject({ kind: "mark", name: "low" });
  // a click on a mark selects its thing, as a part
  const selection = new Selection();
  new Pointed().click(hit, selection, "body axes");
  expect(selection.things).toEqual(["high"]);
  expect(hoverText({ kind: "mark", name: BODY, point: [0, 0, 0] }, NONE)).toBe(
    "body",
  );
});

test("a ray beside a ring by more than its tolerance in pixels gives the part under it", () => {
  const { parts, references } = stage(true);
  const frame = new Group();
  root().add(frame);
  frame.parent!.updateMatrixWorld(true);
  // a ring of 0.1 m about body z through (0.4, 0.7, 0.35), behind the upper part (0.2)
  const ring = {
    frame,
    shapes: [
      {
        kind: "ring" as const,
        centre: [0.4, 0.7, 0.35] as const,
        normal: [0, 0, 1] as const,
        radius: 0.1,
      },
    ],
  };
  const pixel = 0.001; // metres for one pixel at the ring
  const marks = { picks: new Map([["ring", ring]]), pixel_m: () => pixel };
  const tolerance = RING_PICK_PX * pixel;
  const down = (x: number) =>
    new Ray(new Vector3(x, -0.7, 1), new Vector3(0, 0, -1));
  const at = (x: number) =>
    nearest(down(x), parts, references, ALL, "click", marks);
  expect(at(0.5)).toMatchObject({ kind: "mark", name: "ring" });
  expect(at(0.5 + tolerance / 2)).toMatchObject({ kind: "mark", name: "ring" });
  expect(at(0.5 + tolerance * 2)).toMatchObject({
    kind: "part",
    name: "upper",
  });
  expect(at(0.4)).toMatchObject({ kind: "part", name: "upper" }); // inside the ring
});

test("a point mass at the total centre of gravity is picked; beside its ball the disc of the total gives the body", () => {
  const scene = recorded("cat_mass").find((r) => r.message.type === "scene")!
    .message as SceneMessage;
  const cg = scene.mass.total.cg_m;
  const atCentre = craftScene({
    ...scene,
    point_masses: [{ ...scene.point_masses[0], position_m: [...cg] }],
  });
  const marks = new MassMarks();
  const r = root();
  r.add(marks.group);
  const size = 2;
  marks.sync(atCentre, size);
  r.updateMatrixWorld(true);
  const name = atCentre.point_masses[0].name;
  const ball = ballRadius(0.4, scene.mass.total.mass_kg, size);
  // a ray from above (view z = +1) down through a body point (x, y) on the plane of the centre
  const down = (x: number, y: number) =>
    new Ray(new Vector3(x, -y, 1), new Vector3(0, 0, -1));
  const ON: Shown = { loft: () => true, group: () => true, mass: () => true };
  // a zoom at which the disc of the total (CG_DISC_PX pixels) is larger than the ball
  const pixel = 0.01;
  expect(CG_DISC_PX * pixel).toBeGreaterThan(ball);
  const hit = (x: number, y: number) =>
    nearest(down(x, y), new Map(), new Map(), ON, "click", {
      picks: marks.picks,
      pixel_m: () => pixel,
    });
  expect(hit(cg[0], cg[1])).toMatchObject({ kind: "mark", name });
  // between the ball and the edge of the disc of the total: the body
  const beside = (ball + CG_DISC_PX * pixel) / 2;
  expect(hit(cg[0] + beside, cg[1])).toMatchObject({
    kind: "mark",
    name: BODY,
  });
  // out of the disc and far from each ring: nothing
  expect(hit(cg[0] + 1.5 * CG_DISC_PX * pixel, cg[1])).toBeNull();
  marks.dispose();
});

test("the tab aft: a ray through the rudder of the copy as written gives the thing of the piece; its hover text is the written name", () => {
  const d = drawn(undefined, "cat_mass", "aft");
  d.apply();
  d.moved.updateMatrixWorld(true);
  const loft = d.view.parts.get("piece.aft.rudder")!.loft;
  loft.geometry.computeBoundingBox();
  const centre = loft.geometry
    .boundingBox!.clone()
    .applyMatrix4(loft.matrixWorld)
    .getCenter(new Vector3());
  // along +y of the piece, from its port side
  const ray = new Ray(
    new Vector3(centre.x, centre.y - 10, centre.z),
    new Vector3(0, 1, 0),
  );
  const hit = nearest(
    ray,
    d.view.parts,
    d.view.references,
    shownOf(d.scene, d.layers),
  );
  expect(hit).toMatchObject({ kind: "part", name: "piece.aft.rudder" });
  expect(hoverText(hit!, d.scene!.names)).toBe("rudder");
});
