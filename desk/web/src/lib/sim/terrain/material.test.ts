import { describe, expect, it } from 'vitest';
import { DataTexture, FloatType, LinearMipmapLinearFilter, RedFormat, Texture } from 'three';
import { vec3 } from 'three/tsl';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';
import { MeshStandardNodeMaterial } from 'three/webgpu';
import { TERRAIN_FALLBACK_COLOR, createTerrainMaterial, createTileMaterial, setTerrainFade, terrainFade, terrainUniforms } from './material';

const grid = () => new DataTexture(new Float32Array(4 * 4), 4, 4, RedFormat, FloatType);

describe('createTerrainMaterial', () => {
    it('takes over the plugin material’s imagery and elevation', () => {
        const map = new Texture();
        const displacementMap = grid();
        const m = createTerrainMaterial({ map, displacementMap, displacementScale: 2 });
        expect(m.map).toBe(map);
        expect(m.displacementMap).toBe(displacementMap);
        expect(m.displacementScale).toBe(2);
        expect(m.bumpMap).toBeNull();              // normals come from our own height gradient
        expect(m.normalNode).not.toBeNull();
        expect(m.maskNode).not.toBeNull();          // lake-bed discard
    });

    it('is a rough dielectric that receives the cloud shadows', () => {
        const m = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(m.roughness).toBe(1);
        expect(m.metalness).toBe(0);
        expect(m.receivedShadowNode).toBe(cloudReceivedShadow);
    });

    // three's motion vectors take the previous position from the undisplaced geometry (VelocityNode:
    // positionPrevious = positionGeometry) and the current one after the displacement: the heights
    // became tens of pixels of false motion and TRAA dropped the terrain's history (it vibrated).
    it('carries its displaced position into the previous position (motion vectors), one node for every tile', () => {
        const a = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        const b = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(a.positionNode).not.toBeNull();
        expect(b.positionNode).toBe(a.positionNode);
    });
    // The overlay's imagery arrives with a mipmapped filter but no mipmaps (level 0 only): distant fields
    // were undersampled — frozen aliasing still, crawling in motion, vibrating under TRAA's jitter.
    it('mipmaps its imagery and filters it anisotropically (grazing views of distant slopes)', () => {
        const map = new Texture();
        map.generateMipmaps = false;
        map.minFilter = LinearMipmapLinearFilter;
        createTerrainMaterial({ map, displacementMap: grid(), displacementScale: 1 });
        expect(map.generateMipmaps).toBe(true);
        expect(map.minFilter).toBe(LinearMipmapLinearFilter);
        expect(map.anisotropy).toBe(8);
    });
    it('is a neutral grey without imagery', () => {
        const m = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(m.map).toBeNull();
        expect(m.color.getHex()).toBe(TERRAIN_FALLBACK_COLOR);
    });
});

describe('createTerrainMaterial mirror haze', () => {
    it('hazes the reflection pass only when given takram\'s scattering', () => {
        const plain = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(plain.outputNode).toBeNull();
        const transfer = () => ({ transmittance: vec3(1), luminance: vec3(0) });
        const hazed = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 }, transfer);
        expect(hazed.outputNode).not.toBeNull();   // built with the shader (the pass is chosen on the GPU)
    });
});

describe('shared node graph', () => {
    it('gives every tile the same nodes, so a tile adds no shader build', () => {
        const a = createTerrainMaterial({ map: new Texture(), displacementMap: grid(), displacementScale: 1 });
        const b = createTerrainMaterial({ map: new Texture(), displacementMap: grid(), displacementScale: 3 });
        expect(a.normalNode).toBe(b.normalNode);
        expect(a.maskNode).toBe(b.maskNode);
        const transfer = () => ({ transmittance: vec3(1), luminance: vec3(0) });
        const c = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 }, transfer);
        const d = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 }, transfer);
        expect(c.outputNode).toBe(d.outputNode);
        expect(c.normalNode).toBe(a.normalNode);
    });
    it('keeps the per-tile inputs on the material (the texel size of its height grid)', () => {
        const m = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect((m as unknown as { terrainTexel: { x: number; y: number } }).terrainTexel).toMatchObject({ x: 0.25, y: 0.25 });
    });
});

describe('terrainUniforms', () => {
    it('clips just above the water within the water’s reach by default', () => {
        expect(terrainUniforms.clipHeight.value).toBeGreaterThan(0);
        expect(terrainUniforms.clipHeight.value).toBeLessThan(1);
        expect(terrainUniforms.waterRadius.value).toBe(21000);
    });
});

describe('tile fade', () => {
    it('is inactive (fully shown) until a fade starts', () => {
        const m = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(terrainFade(m)!.active).toBe(0);
    });
    it('follows 3d-tiles\' fade states: dithered while a value is strictly between 0 and 1', () => {
        const m = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        setTerrainFade(m, 0.4, 0);
        expect(terrainFade(m)).toEqual({ fadeIn: 0.4, fadeOut: 0, active: 1 });
        setTerrainFade(m, 1, 0.3);
        expect(terrainFade(m)!.active).toBe(1);
        setTerrainFade(m, 1, 0);
        expect(terrainFade(m)!.active).toBe(0);
    });
    it('ignores other materials', () => {
        expect(terrainFade(new MeshStandardNodeMaterial())).toBeNull();
        expect(() => setTerrainFade(new MeshStandardNodeMaterial(), 0.5, 0)).not.toThrow();
    });
});

describe('createTileMaterial (Google 3D tiles)', () => {
    it("is a lit rough dielectric on the tile's own texture, mipmapped", () => {
        const map = new Texture();
        const m = createTileMaterial(map);
        expect(m).toBeInstanceOf(MeshStandardNodeMaterial);
        expect(m.map).toBe(map);
        expect(map.minFilter).toBe(LinearMipmapLinearFilter);
        expect(m.roughness).toBe(1);
        expect(m.metalness).toBe(0);
        expect(m.receivedShadowNode).toBe(cloudReceivedShadow);
        expect(m.displacementMap).toBeNull();
    });

    it("drops flat low surfaces too (Google's photographed water is not flat): a mask of its own, shared by every tile, the open data's unchanged; fades as the terrain", () => {
        const tile = createTileMaterial(null);
        const terrain = createTerrainMaterial({ map: null, displacementMap: grid(), displacementScale: 1 });
        expect(tile.maskNode).not.toBe(terrain.maskNode);
        expect(createTileMaterial(null).maskNode).toBe(tile.maskNode);
        // above the photographed water (−1…+1.2 m around the level), below the quays (+1.4 m and up)
        expect(terrainUniforms.flatClipHeight.value).toBeGreaterThan(terrainUniforms.clipHeight.value);
        expect(terrainUniforms.flatClipHeight.value).toBeLessThan(1.4);
        setTerrainFade(tile, 0.5, 0);
        expect(terrainFade(tile)).toEqual({ fadeIn: 0.5, fadeOut: 0, active: 1 });
    });

    it("the water's mirror hazes it as the terrain (with takram's transfer)", () => {
        const transfer = () => ({ transmittance: vec3(1), luminance: vec3(0) });
        expect(createTileMaterial(null, transfer).outputNode).not.toBeNull();
        expect(createTileMaterial(null).outputNode).toBeNull();
    });
});
