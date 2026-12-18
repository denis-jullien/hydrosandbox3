import { describe, expect, it, vi } from 'vitest';
import { canMirrorTerrain, checkWebGpu, grantedSampledTextures, grantedWorkgroupStorage } from './webgpu';

describe('checkWebGpu', () => {
    it('reports a missing navigator.gpu', async () => {
        expect(await checkWebGpu({})).toEqual({ ok: false, reason: 'navigator.gpu is not available' });
        expect(await checkWebGpu(undefined)).toEqual({ ok: false, reason: 'navigator.gpu is not available' });
    });
    it('reports a null adapter and a throwing requestAdapter', async () => {
        expect(await checkWebGpu({ gpu: { requestAdapter: async () => null } }))
            .toEqual({ ok: false, reason: 'no WebGPU adapter (GPU blocklisted or disabled)' });
        expect(await checkWebGpu({ gpu: { requestAdapter: async () => { throw new Error('boom'); } } }))
            .toEqual({ ok: false, reason: 'requestAdapter failed: boom' });
    });
    it('is ok with an adapter', async () => {
        expect(await checkWebGpu({ gpu: { requestAdapter: async () => ({}) } })).toEqual({ ok: true, requiredLimits: {} });
    });
    it('asks for more sampled textures per stage when the adapter has them (the water samples 18)', async () => {
        const adapter = (n: number) => ({ gpu: { requestAdapter: async () => ({ limits: { maxSampledTexturesPerShaderStage: n } }) } });
        expect(await checkWebGpu(adapter(48))).toEqual({ ok: true, requiredLimits: { maxSampledTexturesPerShaderStage: 32 } });
        expect(await checkWebGpu(adapter(24))).toEqual({ ok: true, requiredLimits: { maxSampledTexturesPerShaderStage: 24 } });
        expect(await checkWebGpu(adapter(16))).toEqual({ ok: true, requiredLimits: {} });
    });
    it('asks for 10 storage buffers per stage when the adapter has them (the spray lands on sea + wake: 9)', async () => {
        const adapter = (n: number) => ({ gpu: { requestAdapter: async () => ({ limits: { maxStorageBuffersPerShaderStage: n } }) } });
        expect(await checkWebGpu(adapter(16))).toEqual({ ok: true, requiredLimits: { maxStorageBuffersPerShaderStage: 10 } });
        expect(await checkWebGpu(adapter(8))).toEqual({ ok: true, requiredLimits: {} });
    });
});

describe('sampled texture budget', () => {
    it('mirrors the terrain only with more than the default 16 textures per stage', () => {
        expect(canMirrorTerrain(16)).toBe(false);
        expect(canMirrorTerrain(17)).toBe(false);   // the wake grid's texture joins the reflector's
        expect(canMirrorTerrain(18)).toBe(true);
        expect(canMirrorTerrain(24)).toBe(true);
    });
    it('knows what the device was granted', () => {
        expect(grantedSampledTextures({})).toBe(16);
        expect(grantedSampledTextures({ maxSampledTexturesPerShaderStage: 32 })).toBe(32);
    });
});

describe('adapter probe', () => {
    it('asks for the adapter three will use (featureLevel compatibility), so the limits match its device', async () => {
        const requestAdapter = vi.fn(async () => ({ limits: { maxSampledTexturesPerShaderStage: 48 } }));
        await checkWebGpu({ gpu: { requestAdapter } });
        expect(requestAdapter).toHaveBeenCalledWith({ featureLevel: 'compatibility' });
    });
});

describe('workgroup storage (the FFT keeps a whole row on chip)', () => {
    it('asks for 32 KB when the adapter has more than the default 16 KB (a 2048-point row)', async () => {
        const adapter = (n: number) => ({ gpu: { requestAdapter: async () => ({ limits: { maxComputeWorkgroupStorageSize: n } }) } });
        expect(await checkWebGpu(adapter(49152))).toEqual({ ok: true, requiredLimits: { maxComputeWorkgroupStorageSize: 32768 } });
        expect(await checkWebGpu(adapter(20000))).toEqual({ ok: true, requiredLimits: { maxComputeWorkgroupStorageSize: 20000 } });
        expect(await checkWebGpu(adapter(16384))).toEqual({ ok: true, requiredLimits: {} });
    });
    it('knows what the device was granted', () => {
        expect(grantedWorkgroupStorage({})).toBe(16384);
        expect(grantedWorkgroupStorage({ maxComputeWorkgroupStorageSize: 32768 })).toBe(32768);
    });
});
