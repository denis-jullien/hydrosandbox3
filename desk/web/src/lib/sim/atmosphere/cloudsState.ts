// Whether the takram clouds are drawing and whether they failed to load — plain stores, so the
// sidebar and the render pipeline can read them on any route without importing takram.
import { writable } from 'svelte/store';

export const takramCloudsActive = writable(false);
export const takramCloudsUnavailable = writable(false);

/** Runs one clouds frame; a throw (e.g. a node-build failure) is reported instead of escaping into
 *  the render loop, where it would abort the frame's later tasks every frame. */
export function guardedCloudsFrame(frame: () => void, onError: (e: unknown) => void): boolean {
    try {
        frame();
        return true;
    } catch (e) {
        onError(e);
        return false;
    }
}
