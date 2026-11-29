// The box of selected things in view axes (the world of the stage), for `fit`: a part is the
// box of its loft, a reference the box of its meshes, a frame its pivot (a point: `fit` gives
// each side its least extent). A servo or a shaft has nothing drawn: it adds nothing.
import { Box3, Vector3, type Object3D } from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import type { CraftView } from "./craft.ts";

/** `root`: the turned root of the stage (body axes); its world matrices must be current. */
export function boxOfThings(
  things: readonly string[],
  view: Pick<CraftView, "parts" | "references">,
  scene: SceneMessage | null,
  root: Object3D,
): Box3 {
  const box = new Box3();
  for (const thing of things) {
    const part = view.parts.get(thing);
    if (part) {
      box.expandByObject(part.loft);
      continue;
    }
    if (thing.startsWith("references.")) {
      for (const mesh of view.references.get(thing.slice(11))?.values() ?? [])
        box.expandByObject(mesh);
      continue;
    }
    if (thing.startsWith("frames.")) {
      const frame = scene?.frames.find((f) => f.name === thing.slice(7));
      if (frame)
        box.expandByPoint(root.localToWorld(new Vector3(...frame.pivot)));
    }
  }
  return box;
}
