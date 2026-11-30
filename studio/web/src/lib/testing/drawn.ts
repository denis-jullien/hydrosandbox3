// A drawn view for the unit tests: a session that got the whole record of the guide catamaran
// (or of its variant with the point masses and a radar), the craft view, the marks, the mass
// marks and the grid synced on it, and layers that follow its references.
import { Link } from "#lib/link/client.ts";
import type { ReferenceGroup, ReferenceRead } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { CraftView } from "#lib/view/craft.ts";
import { GridAxes, gridSize } from "#lib/view/grid.ts";
import { craftSize, MassMarks } from "#lib/view/mass_marks.ts";
import { SceneMarks } from "#lib/view/marks.ts";
import { applyShown, type Shows } from "#lib/view/show.ts";
import { recorded } from "./record.ts";
import { fakeSockets } from "./socket.ts";

/** `groups`: when given, the recorded reference `planform` (4 triangles) has these groups.
 *  `name`: the record. */
export function drawn(
  groups?: Partial<ReferenceGroup>[],
  name: "cat" | "cat_mass" = "cat",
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
  const view = new CraftView();
  view.sync(session.scene, session.parts, session.references);
  const marks = new SceneMarks();
  marks.sync(session.scene);
  const mass = new MassMarks();
  mass.sync(session.scene, craftSize(view.parts, session.scene));
  const grid = new GridAxes();
  grid.sync(gridSize(view.parts, session.scene));
  const layers = new Layers();
  layers.takeReferences(session.references);
  const apply = (selected: string[] = [], shows: Shows = {}) =>
    applyShown(view, marks, mass, grid, session.scene, layers, selected, shows);
  return { session, view, marks, mass, grid, layers, apply };
}
