// What a render-pipeline build creates and must dispose on the next rebuild: the passes, the effects'
// render targets and every RTT (convertToTexture) — a full-screen target each, leaked on every switch
// click otherwise (the final review of the scene polish).
type Disposable = { dispose(): void };
const disposable = (n: unknown): n is Disposable => !!n && typeof (n as Disposable).dispose === 'function';

export class NodeOwner {
    private readonly nodes = new Set<Disposable>();

    /** Keeps `n` (if it can be disposed) for disposeAll; returns it unchanged. */
    own<T>(n: T): T {
        if (disposable(n)) this.nodes.add(n);
        return n;
    }

    /** A node and the RTT its input was wrapped in by its TSL function — traa() (beautyNode), smaa() /
     *  fxaa() (textureNode) call convertToTexture on their input and their dispose leaves that copy. */
    ownWithInput<T>(n: T): T {
        this.own(n);
        const m = n as { beautyNode?: { isRTTNode?: boolean }; textureNode?: { isRTTNode?: boolean } };
        for (const input of [m.beautyNode, m.textureNode]) if (input?.isRTTNode) this.own(input);
        return n;
    }

    disposeAll(): void {
        for (const n of this.nodes) n.dispose();
        this.nodes.clear();
    }

    get size(): number {
        return this.nodes.size;
    }
}
