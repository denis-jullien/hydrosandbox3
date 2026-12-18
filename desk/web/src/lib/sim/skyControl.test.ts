import { describe, expect, it, vi } from 'vitest';
import { Vector2 } from 'three';
import { applyShadowMapSize } from './skyControl';

describe('applyShadowMapSize', () => {
    it('only sets mapSize and keeps the map: WebGPU ShadowNode resizes it itself; nulling it threw', () => {
        const map = { dispose: vi.fn() };
        const shadow = { mapSize: new Vector2(1024, 1024), map };
        expect(applyShadowMapSize(shadow, 4096)).toBe(true);
        expect(shadow.mapSize.x).toBe(4096);
        expect(shadow.mapSize.y).toBe(4096);
        expect(shadow.map).toBe(map);
        expect(map.dispose).not.toHaveBeenCalled();
        expect(applyShadowMapSize(shadow, 4096)).toBe(false);          // unchanged → no-op
    });
});
