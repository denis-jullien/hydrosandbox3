// /viewer requires native WebGPU (compute for clouds / foam / spray in later sub-projects). The
// default device limits allow 16 sampled textures per shader stage; the water
// with the terrain's reflection and the wake grid samples 18, so ask for what the adapter has (up to 32); without
// it the terrain is not mirrored.

import { writable } from 'svelte/store';

type AdapterLimits = { maxSampledTexturesPerShaderStage?: number; maxStorageBuffersPerShaderStage?: number; maxComputeWorkgroupStorageSize?: number };
type GpuNavigator = { gpu?: { requestAdapter(options?: { featureLevel?: string }): Promise<{ limits?: AdapterLimits } | null> } } | undefined;
export type RequiredLimits = { maxSampledTexturesPerShaderStage?: number; maxStorageBuffersPerShaderStage?: number; maxComputeWorkgroupStorageSize?: number };

const DEFAULT_SAMPLED_TEXTURES = 16;
const WANTED_SAMPLED_TEXTURES = 32;
// The water's fragment stage with the terrain's reflector and the wake grid.
const WATER_WITH_TERRAIN_REFLECTION = 18;
// Storage buffers per stage: the default 8; the spray's landing kernel binds 9 (sea + the wake's bands).
const DEFAULT_STORAGE_BUFFERS = 8;
const WANTED_STORAGE_BUFFERS = 10;
// Workgroup storage: the default 16 KB holds a 1024-point FFT row (two complex lanes, vec4 f32);
// High's 2048² strut band keeps a 2048-point row on chip: 32 KB.
const DEFAULT_WORKGROUP_STORAGE = 16384;
const WANTED_WORKGROUP_STORAGE = 32768;

/** Sampled textures per stage on a device created with these limits. */
export const grantedSampledTextures = (limits: RequiredLimits): number =>
    limits.maxSampledTexturesPerShaderStage ?? DEFAULT_SAMPLED_TEXTURES;

export const canMirrorTerrain = (sampledTextures: number): boolean => sampledTextures >= WATER_WITH_TERRAIN_REFLECTION;

/** Set by the viewer when it creates the renderer. */
export const deviceSampledTextures = writable(DEFAULT_SAMPLED_TEXTURES);

/** Workgroup storage (bytes) on a device created with these limits. */
export const grantedWorkgroupStorage = (limits: RequiredLimits): number =>
    limits.maxComputeWorkgroupStorageSize ?? DEFAULT_WORKGROUP_STORAGE;

/** Set by the viewer when it creates the renderer. */
export const deviceWorkgroupStorage = writable(DEFAULT_WORKGROUP_STORAGE);

export async function checkWebGpu(nav: GpuNavigator): Promise<{ ok: true; requiredLimits: RequiredLimits } | { ok: false; reason: string }> {
    if (!nav?.gpu) return { ok: false, reason: 'navigator.gpu is not available' };
    try {
        // The options three's WebGPUBackend requests its adapter with: its device gets these limits.
        const adapter = await nav.gpu.requestAdapter({ featureLevel: 'compatibility' });
        if (!adapter) return { ok: false, reason: 'no WebGPU adapter (GPU blocklisted or disabled)' };
        const max = adapter.limits?.maxSampledTexturesPerShaderStage ?? DEFAULT_SAMPLED_TEXTURES;
        const storage = adapter.limits?.maxStorageBuffersPerShaderStage ?? DEFAULT_STORAGE_BUFFERS;
        const wg = adapter.limits?.maxComputeWorkgroupStorageSize ?? DEFAULT_WORKGROUP_STORAGE;
        return {
            ok: true,
            requiredLimits: {
                ...(max > DEFAULT_SAMPLED_TEXTURES ? { maxSampledTexturesPerShaderStage: Math.min(max, WANTED_SAMPLED_TEXTURES) } : {}),
                ...(storage > DEFAULT_STORAGE_BUFFERS ? { maxStorageBuffersPerShaderStage: Math.min(storage, WANTED_STORAGE_BUFFERS) } : {}),
                ...(wg > DEFAULT_WORKGROUP_STORAGE ? { maxComputeWorkgroupStorageSize: Math.min(wg, WANTED_WORKGROUP_STORAGE) } : {}),
            },
        };
    } catch (e) {
        return { ok: false, reason: `requestAdapter failed: ${(e as Error).message}` };
    }
}
