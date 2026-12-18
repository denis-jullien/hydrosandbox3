// The mounted terrain's tile group (null without terrain; the clouds stop at it). A tiny module so its
// readers do not pull in 3d-tiles-renderer.
import { writable } from 'svelte/store';
import type { Object3D } from 'three';

export const activeTerrain = writable<Object3D | null>(null);

/** The DEM water level (m) the terrain measured at the location (null without terrain): the map
 *  anchor's land check compares the DEM under the boat with it. */
export const terrainWaterLevel = writable<number | null>(null);
