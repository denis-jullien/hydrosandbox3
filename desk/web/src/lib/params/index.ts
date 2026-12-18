// The app's tracked parameter sources, one per id (the sidebar asks for them on every render).
import { rosConnection } from '$lib/stores/ros-connection';
import { reportedParams } from './reported';
import { trackSource, type ParamSource, type TrackedSource } from './source';

const cache = new Map<string, TrackedSource>();

export function trackedSource(id: string, make: () => ParamSource): TrackedSource {
    let t = cache.get(id);
    if (!t) cache.set(id, (t = trackSource(make(), { reported: reportedParams, connection: rosConnection })));
    return t;
}
