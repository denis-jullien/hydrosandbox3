// The water's mirror (the terrain and the boat), or null: set by its owner under the Atmosphere sky,
// read by the water's material. A tiny module so its readers do not pull in the reflector.
import { writable } from 'svelte/store';
import type { WaterReflection } from './waterReflection';

export const waterReflection = writable<WaterReflection | null>(null);
