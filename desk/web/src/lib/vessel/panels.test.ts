import { describe, expect, it } from 'vitest';
import { colourRamp, expandFacetPanels, panelColours } from './panels';

const rgb = (rgba: Uint8Array, i: number) => Array.from(rgba.slice(4 * i, 4 * i + 3));
const GREEN = [0, 255, 0], YELLOW = [255, 255, 0], RED = [255, 0, 0], GREY = [128, 128, 128];

describe('colourRamp', () => {
    it('runs green → yellow → red and clamps', () => {
        expect(colourRamp(-1)).toEqual([0, 1, 0]);
        expect(colourRamp(0.5)).toEqual([1, 1, 0]);
        expect(colourRamp(2)).toEqual([1, 0, 0]);
    });
});

describe('panelColours', () => {
    it('maps a declared regime range absolutely', () => {
        const c = panelColours([0, 0.5, 1], 'regime', 0, 1);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2)]).toEqual([GREEN, YELLOW, RED]);
        expect(c[3]).toBe(255);
    });
    it('uses a sequential declared range, but auto-ranges a degenerate one', () => {
        expect(rgb(panelColours([2, 4], 'sequential', 0, 8), 1)).toEqual(YELLOW);
        const auto = panelColours([2, 4], 'sequential', 3, 3);
        expect([rgb(auto, 0), rgb(auto, 1)]).toEqual([YELLOW, RED]);
    });
    it('auto-ranges diverging and auto signals by max |v|', () => {
        const c = panelColours([-2, 1, 0], 'diverging', -1, 1);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2)]).toEqual([RED, YELLOW, GREEN]);
    });
    it('paints an all-zero sample green', () => {
        expect(rgb(panelColours([0, 0], 'auto', 0, 0), 1)).toEqual(GREEN);
    });
    it('paints non-finite values grey and ranges the finite ones', () => {
        const c = panelColours([2, Number.NaN, Number.POSITIVE_INFINITY, 1], 'auto', 0, 0);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2), rgb(c, 3)]).toEqual([RED, GREY, GREY, YELLOW]);
    });
});

describe('expandFacetPanels', () => {
    const sidecar = (...panels: number[]) => {
        const buffer = new ArrayBuffer(2 * panels.length);
        const view = new DataView(buffer);
        panels.forEach((p, i) => view.setUint16(2 * i, p, true));
        return buffer;
    };
    it("gives a facet's three vertices its panel (little-endian uint16)", () => {
        expect(Array.from(expandFacetPanels(sidecar(7, 300), 6))).toEqual([7, 7, 7, 300, 300, 300]);
    });
    it('rejects a sidecar that does not match the mesh', () => {
        expect(() => expandFacetPanels(sidecar(1, 2), 9)).toThrow('sidecar has 2 facets, mesh has 3');
        expect(() => expandFacetPanels(new ArrayBuffer(3), 3)).toThrow('odd');
    });
});
