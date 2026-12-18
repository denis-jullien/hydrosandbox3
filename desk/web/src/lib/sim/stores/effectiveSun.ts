// Effective sun state: re-derived from environment + location, and every second in real time.
import { derived, readable } from 'svelte/store';
import { environment } from './environment';
import { location } from './location';
import { sunFromEnvironment } from '$lib/sim/sunSource';

const clock = readable(new Date(), (set) => {
    const id = setInterval(() => set(new Date()), 1000);
    return () => clearInterval(id);
});

export const effectiveSun = derived([environment, location, clock], ([env, loc, now]) => sunFromEnvironment(env, loc, now));
