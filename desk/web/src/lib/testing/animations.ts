// Component tests under happy-dom: it rejects an animation's `finished` promise when Svelte cancels a
// transition on destroy (a browser creates that promise only when asked for), which vitest reports as an
// unhandled rejection. Call once in a test file that mounts something with a transition.
import { afterAll, beforeAll } from 'vitest';

export function observeCancelledAnimations(): void {
    const animate = Element.prototype.animate;
    beforeAll(() => {
        Element.prototype.animate = function (this: Element, ...args: Parameters<Element['animate']>) {
            const a = animate.apply(this, args);
            a.finished.catch(() => {});
            return a;
        };
    });
    afterAll(() => {
        Element.prototype.animate = animate;
    });
}
