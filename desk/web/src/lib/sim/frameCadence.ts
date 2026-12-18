// Per-frame CPU work that tolerates a frame's staleness runs every n-th frame: three's per-draw cost
// (≈ 20 µs) made the terrain's ~90 tiles, drawn by its traversal's frame, the clouds' occluder and the
// water's mirror, about half of a frame's CPU.

/** True on every n-th call, from call `phase` (0: the first). The throttled jobs take different phases so
 *  they share the frames rather than piling onto the same ones: the mirror 0, the clouds' occluder and
 *  the terrain's traversal 1. */
export function everyNth(n: number, phase = 0): () => boolean {
    let i = -1;
    return () => (i = (i + 1) % n) === phase;
}

/** A node's updateBefore (e.g. three's reflector render) only when due; it keeps its last result between. */
export function throttleUpdateBefore<F, R>(node: { updateBefore: (frame: F) => R }, due: () => boolean): void {
    const update = node.updateBefore.bind(node);
    node.updateBefore = (frame: F) => (due() ? update(frame) : (undefined as R));
}
