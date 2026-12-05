import { Matrix4, Vector3 } from "three/webgpu";
import { expect, test } from "vitest";
import type { SourceMade } from "#lib/link/protocol.ts";
import { madeSourceOf, sourceStateOf } from "#lib/panels/source.ts";
import { Work } from "#lib/state/work.svelte.ts";
import { drawn } from "#lib/testing/drawn.ts";
import { madeLatticesOf, madeReference } from "#lib/testing/made.ts";
import { recorded } from "#lib/testing/record.ts";
import { applyShown } from "./show.ts";
import { fileMatrix } from "./source_view.ts";

const FRONT = "assets/front_251017_v4.foil";
const HULL = "assets/MINIPOC_2m_cut.stl";

/** The MiniPOC drawn with its mesh and both references read, and the work of the tab of the
 *  file `file`. */
function tabOf(file: string) {
  const view = drawn("minipoc", [
    ...madeLatticesOf("minipoc"),
    madeReference("MINIPOC_2m_cut", [{ name: "hull", first: 0, count: 4 }]),
    madeReference("minipoc_surfaces_and_points", [
      { name: "surfaces", first: 0, count: 4 },
    ]),
  ]);
  const work = new Work(file);
  work.take(view.session.craft!, view.session.tree);
  work.layers.takeReferences(view.session.references);
  const apply = (selected: string[] = []) =>
    applyShown(
      view.view,
      view.marks,
      view.mass,
      view.grid,
      view.scene,
      work.layers,
      selected,
    );
  return { ...view, work, apply };
}

/** The names of the parts whose loft shows, and of the references with a group that shows. */
function shownThings(view: ReturnType<typeof tabOf>["view"]): string[] {
  return [
    ...[...view.parts].filter(([, o]) => o.loft.visible).map(([n]) => n),
    ...[...view.references]
      .filter(([, meshes]) => [...meshes.values()].some((m) => m.visible))
      .map(([n]) => `references.${n}`),
  ];
}

test("in the tab of the front file only its three parts are shown: no other part, no reference, no mass mark, no frame, also when they are selected", () => {
  const { view, marks, mass, work, apply } = tabOf(FRONT);
  work.layers.set("frames", true);
  work.layers.set("mass", true);
  apply(["rudder_port", "references.MINIPOC_2m_cut", "body"]);
  expect(shownThings(view)).toEqual([
    "front_foil",
    "front_strut_port",
    "front_strut_stbd",
  ]);
  for (const group of mass.objects.values()) expect(group.visible).toBe(false);
  for (const group of marks.frames.values()) expect(group.visible).toBe(false);
});

test("in the tab of the hull only that reference is shown", () => {
  const { view, apply } = tabOf(HULL);
  apply();
  expect(shownThings(view)).toEqual(["references.MINIPOC_2m_cut"]);
});

test("the triad of the tab is at origin_m with the rows of axes: the grid and its axis lines go to the place of the file", () => {
  const foil = sourceOf(FRONT);
  const matrix = fileMatrix(foil)!;
  const place = (p: [number, number, number]) =>
    new Vector3(...p).applyMatrix4(matrix).toArray();
  expect(place([0, 0, 0])).toEqual(foil.origin_m);
  for (const k of [0, 1, 2]) {
    const unit: [number, number, number] = [0, 0, 0];
    unit[k] = 1;
    place(unit).forEach((value, i) =>
      expect(value).toBeCloseTo(foil.origin_m[i] + foil.axes[k][i], 12),
    );
  }
  expect(fileMatrix(null)).toBe(null);
  // the grid and its axis lines start at the origin of the file
  const { grid } = tabOf(FRONT);
  grid.place(matrix);
  grid.group.updateMatrixWorld();
  grid
    .axisStart()
    .toArray()
    .forEach((value, i) => expect(value).toBeCloseTo(foil.origin_m[i], 12));
  // the craft tab: the body axes again
  grid.place(null);
  grid.group.updateMatrixWorld();
  expect(grid.axisStart().toArray()).toEqual([0, 0, 0]);
  expect(grid.group.matrix.equals(new Matrix4())).toBe(true);
});

test("the grid stays on the body origin while the source of the file is not that of the craft shown", () => {
  const { session } = tabOf(FRONT);
  const shown = { craft: session.craft, craftOfThisLink: true };
  // the source of the craft: the grid goes to the file
  expect(
    fileMatrix(madeSourceOf(sourceStateOf(shown, session.sources, [], FRONT))),
  ).not.toBe(null);
  // a new digest of the file in the craft: the held source is old, the grid stays
  const craft = structuredClone(session.craft!);
  craft.files = craft.files.map((file) =>
    file.shown === FRONT ? { ...file, source: "another digest" } : file,
  );
  const state = sourceStateOf(
    { craft, craftOfThisLink: true },
    session.sources,
    [],
    FRONT,
  );
  expect(fileMatrix(madeSourceOf(state))).toBe(null);
});

/** The made `source` message of the file `file` in the record of the MiniPOC. */
function sourceOf(file: string): SourceMade {
  const found = recorded("minipoc")
    .map(({ message }) => message)
    .find(
      (message): message is SourceMade =>
        message.type === "source" &&
        message.file === file &&
        !("error" in message),
    );
  if (found === undefined) throw new Error(`no source of ${file}`);
  return found;
}
