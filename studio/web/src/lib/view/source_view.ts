// The view of the tab of a source file (state/tabs.svelte.ts). The tab draws the same objects
// as the craft tab, with no copy of an array: its layers show only the things of its file
// (`Layers.only`, view/show.ts), and the grid with its three axis lines goes to the origin of
// the file, along the axes of the file (`fileMatrix`: the triad of the tab). The parts and the
// references stay in body axes: the view of the tab is the body view of the file alone, with the
// axes of the file on it. The view cube and the triad beside it stay those of the body axes.
import { Matrix4, Vector3 } from "three/webgpu";
import type { SourceMade } from "#lib/link/protocol.ts";

/** The matrix from the axes of the file of `source` to the body axes: its columns are the rows
 *  of `axes` (the unit axes of the file in body axes) and `origin_m`. Null with no source (the
 *  craft tab, or a source that is not of the craft shown: panels/source.ts, `madeSourceOf`). */
export function fileMatrix(source: SourceMade | null): Matrix4 | null {
  if (source === null) return null;
  const [x, y, z] = source.axes.map((row) => new Vector3(...row));
  return new Matrix4()
    .makeBasis(x, y, z)
    .setPosition(new Vector3(...source.origin_m));
}
