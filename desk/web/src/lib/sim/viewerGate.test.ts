import { describe, expect, it } from 'vitest';
import { viewerState } from './viewerGate';

describe('what the 3D viewer shows', () => {
    it('checking until the WebGPU check resolves; WebGPU missing first; then the scene, or the sky failure card', () => {
        expect(viewerState('checking', null)).toBe('checking');
        expect(viewerState('no adapter', null)).toBe('webgpu-missing');
        expect(viewerState('no adapter', {})).toBe('webgpu-missing');
        expect(viewerState('ok', {})).toBe('scene');
        expect(viewerState('ok', null)).toBe('sky-failed');
    });
});
