// A drawn view for the unit tests: a session that got the whole record of the guide catamaran
// (or of its variant with the point masses and a radar), the scene of a tab (the craft, or the
// piece `use`: view/tab_scene.ts), the craft view, the marks, the mass marks and the grid
// synced on it, and layers that follow its references. The parts, the hinge lines and the
// outline are in the group of the arrays (`moved`), placed as the page places it
// (`placeArrays`).
import { Group } from "three/webgpu";
import { Link } from "#lib/link/client.ts";
import type {
  ReferenceGroup,
  ReferenceRead,
  SceneMessage,
} from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { CraftView } from "#lib/view/craft.ts";
import { GridAxes, gridSize } from "#lib/view/grid.ts";
import { craftSize, MassMarks } from "#lib/view/mass_marks.ts";
import { SceneMarks } from "#lib/view/marks.ts";
import { applyShown, type Shows } from "#lib/view/show.ts";
import {
  craftScene,
  placeArrays,
  sceneOfTab,
  type TabScene,
} from "#lib/view/tab_scene.ts";
import { recorded } from "./record.ts";
import { fakeSockets } from "./socket.ts";

/** `groups`: when given, the recorded reference `planform` (4 triangles) has these groups.
 *  `name`: the record. `use`: the piece of the tab (null: the craft tab). */
export function drawn(
  groups?: Partial<ReferenceGroup>[],
  name: "cat" | "cat_mass" = "cat",
  use: string | null = null,
) {
  const record = recorded(name);
  if (groups) {
    const entry = record.find((r) => r.message.type === "reference")!;
    const message = entry.message as ReferenceRead;
    entry.message = {
      ...message,
      groups: groups.map((g, k) => ({
        name: `g${k}`,
        layer: [],
        colour: null,
        visible: true,
        first: 0,
        count: 0,
        ...g,
      })),
    };
  }
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  sockets.made[0].open();
  sockets.made[0].play(record);
  const scene = sceneOfTab(session.scene, session.craft, use);
  const view = new CraftView();
  view.sync(scene, session.parts, session.references);
  const marks = new SceneMarks();
  marks.sync(scene);
  const moved = new Group();
  moved.add(view.group, marks.hingeGroup);
  placeArrays(moved, scene);
  const mass = new MassMarks();
  mass.sync(scene, craftSize(session.scene, session.parts));
  const grid = new GridAxes();
  grid.sync(gridSize(view.parts, scene, moved.matrix));
  const layers = new Layers(use === null);
  layers.takeReferences(session.references);
  const apply = (selected: string[] = [], shows: Shows = {}) =>
    applyShown(view, marks, mass, grid, scene, layers, selected, shows);
  return { session, scene, view, marks, mass, grid, layers, moved, apply };
}

/** The scene of the craft tab of a scene message (view/tab_scene.ts), or null. */
export const tabOf = (scene: SceneMessage | null): TabScene | null =>
  scene === null ? null : craftScene(scene);
