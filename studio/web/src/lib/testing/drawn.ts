// A drawn view for the unit tests: a session that got the whole record `name` (the small craft
// by default) and then the messages `more` (a made reference, made lattices: testing/made.ts),
// the scene of the craft (view/sets.ts, `craftScene`), the craft view, the marks, the mass
// marks and the grid synced on it, and layers that follow its references. The parts and the
// hinge lines are in the group of the arrays (`arrays`), as the page has them
// (view/drawing.ts).
import { Group } from "three/webgpu";
import { Link } from "#lib/link/client.ts";
import type { SceneMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { CraftView } from "#lib/view/craft.ts";
import { GridAxes, gridSize } from "#lib/view/grid.ts";
import { craftSize, MassMarks } from "#lib/view/mass_marks.ts";
import { SceneMarks } from "#lib/view/marks.ts";
import { applyShown, type Shows } from "#lib/view/show.ts";
import { craftScene, type CraftScene } from "#lib/view/sets.ts";
import { recorded, type Recorded, type RecordName } from "./record.ts";
import { fakeSockets } from "./socket.ts";

export function drawn(name: RecordName = "small", more: Recorded[] = []) {
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  sockets.made[0].open();
  sockets.made[0].play([...recorded(name), ...more]);
  const scene = craftSceneOf(session.scene);
  const view = new CraftView();
  view.sync(scene, session.parts, session.lattices, session.references);
  const marks = new SceneMarks({
    frame: "#10151c",
    hinge: "#cc3311",
    chosen: "#1c58c7",
    casing: "#ffffff",
  });
  marks.sync(scene);
  const arrays = new Group();
  arrays.add(view.group, marks.hingeGroup);
  const mass = new MassMarks();
  mass.sync(scene, craftSize(session.scene, session.parts));
  const grid = new GridAxes();
  grid.sync(gridSize(view.parts, scene));
  const layers = new Layers();
  layers.takeReferences(session.references);
  const apply = (selected: string[] = [], shows: Shows = {}) =>
    applyShown(view, marks, mass, grid, scene, layers, selected, shows);
  return { session, scene, view, marks, mass, grid, layers, arrays, apply };
}

/** The scene of the craft of a scene message (view/sets.ts), or null. */
export const craftSceneOf = (scene: SceneMessage | null): CraftScene | null =>
  scene === null ? null : craftScene(scene);
