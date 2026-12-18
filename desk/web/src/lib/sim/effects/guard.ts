// A layer's per-frame work, dropped (once) when it throws: logged, the owner hides the layer and
// shows a card note; the water never depends on a layer.
export function guardLayer(name: string, fn: () => void, onDrop: (name: string, e: unknown) => void): () => void {
    let dropped = false;
    return () => {
        if (dropped) return;
        try {
            fn();
        } catch (e) {
            dropped = true;
            console.error(`[water effects] ${name} dropped`, e);
            onDrop(name, e);
        }
    };
}
