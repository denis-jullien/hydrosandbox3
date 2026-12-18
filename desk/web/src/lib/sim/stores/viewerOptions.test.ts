import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { viewerOptions } from './viewerOptions';

describe('exact surface', () => {
    it('is off by default and toggles', () => {
        expect(get(viewerOptions).exactSurface).toBe(false);
        viewerOptions.toggleExactSurface();
        expect(get(viewerOptions).exactSurface).toBe(true);
        viewerOptions.toggleExactSurface();
    });
});

describe('component checks (session only)', () => {
    it('the trail layer is shown by default and toggles', () => {
        expect(get(viewerOptions).showTrail).toBe(true);
        viewerOptions.toggleTrail();
        expect(get(viewerOptions).showTrail).toBe(false);
        viewerOptions.toggleTrail();
    });
    it("the strut grid: the quality's default, or 1024 / 2048", () => {
        expect(get(viewerOptions).strutGrid).toBe('auto');
        viewerOptions.setStrutGrid(2048);
        expect(get(viewerOptions).strutGrid).toBe(2048);
        viewerOptions.setStrutGrid(1024);
        expect(get(viewerOptions).strutGrid).toBe(1024);
        viewerOptions.setStrutGrid('auto');
        expect(get(viewerOptions).strutGrid).toBe('auto');
    });
});

describe('camera mode', () => {
    it('is free by default (the camera keeps its world direction) and cycles free → follow → on board', () => {
        expect(get(viewerOptions).cameraMode).toBe('free');
        viewerOptions.cycleCamera();
        expect(get(viewerOptions).cameraMode).toBe('follow');
        viewerOptions.cycleCamera();
        expect(get(viewerOptions).cameraMode).toBe('pov');
        viewerOptions.cycleCamera();
        expect(get(viewerOptions).cameraMode).toBe('free');
    });
});

// The vortex-wake layer (/fcs/vortices): off by default (it subscribes only while shown), its Γ summed
// over coincident segments unless raw per horseshoe, its colour range automatic unless fixed.
describe('vortex layer', () => {
    it('off by default; toggles', () => {
        expect(get(viewerOptions).showVortices).toBe(false);
        viewerOptions.toggleVortices();
        expect(get(viewerOptions).showVortices).toBe(true);
        viewerOptions.toggleVortices();
    });
    it('net strength by default; raw per horseshoe as an option', () => {
        expect(get(viewerOptions).vortexRaw).toBe(false);
        viewerOptions.toggleVortexRaw();
        expect(get(viewerOptions).vortexRaw).toBe(true);
        viewerOptions.toggleVortexRaw();
    });
    it('automatic colour range by default; a fixed one (positive) when set', () => {
        expect(get(viewerOptions).vortexFixedRange).toBeNull();
        viewerOptions.setVortexFixedRange(0.5);
        expect(get(viewerOptions).vortexFixedRange).toBe(0.5);
        viewerOptions.setVortexFixedRange(-1);
        expect(get(viewerOptions).vortexFixedRange).toBe(0.5);           // not a range: ignored
        viewerOptions.setVortexFixedRange(null);
        expect(get(viewerOptions).vortexFixedRange).toBeNull();
    });
});
