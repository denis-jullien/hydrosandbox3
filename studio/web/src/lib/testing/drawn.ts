// A drawn view for the unit tests: a session that got the whole record of the guide catamaran,
// the craft view and the marks synced on it, and layers that follow its references.
import { Link } from "#lib/link/client.ts";
import type { ReferenceGroup, ReferenceRead } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { CraftView } from "#lib/view/craft.ts";
import { SceneMarks } from "#lib/view/marks.ts";
import { applyShown } from "#lib/view/show.ts";
import { recorded } from "./record.ts";
import { fakeSockets } from "./socket.ts";

/** `groups`: when given, the recorded reference `planform` (4 triangles) has these groups. */
export function drawn(groups?: Partial<ReferenceGroup>[]) {
  const record = recorded();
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
  const layers = new Layers();
  layers.takeReferences(session.references);
  const apply = (selected: string[] = [], mesh = false) =>
    applyShown(view, marks, session.scene, layers, selected, mesh);
  return { session, view, marks, layers, apply };
}
