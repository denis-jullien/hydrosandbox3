// The Google tiles layer's status and attributions — a tiny module the UI reads without pulling in
// 3d-tiles-renderer (as active.ts for the terrain group).
import { writable } from 'svelte/store';

export type GoogleTilesStatus =
    | { state: 'idle' }
    | { state: 'loading' }
    | { state: 'streaming' }
    | { state: 'unlevelled' }
    | { state: 'error'; message: string };

export const googleTilesStatus = writable<GoogleTilesStatus>({ state: 'idle' });
/** Google's data credits for the tiles in view ('' when none): shown with the Google logo. */
export const googleAttributions = writable<string>('');
/** The Google key that last failed (rejected, no session): the open data shows until the key changes. */
export const googleFailedKey = writable<string | null>(null);
