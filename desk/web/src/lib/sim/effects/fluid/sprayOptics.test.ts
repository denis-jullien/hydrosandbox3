import { describe, expect, it } from 'vitest';
import { CustomBlending, DepthTexture, DirectionalLight, LessEqualCompare, OneFactor, Vector3, WebGPUCoordinateSystem } from 'three';
import {
    GLINT_CAP, R_BLEND, R_MIN, THICKNESS_BLEND, ellipsoidProjection, alphaFromCoverage, sprayCoverageScale, comparableShadowMap, glintAlpha, glintLobe, glintScale,
    SCATTER_ALBEDO, isotropicShare, safeSprayNormal, shadowCoord, sprayAlpha, sprayScatter, splatFootprint, sprayPhase, surfaceWeight,
} from './sprayOptics';

describe('the spray optics (spec §1–3)', () => {
    // The footprint part's integral over its disc (texel units).
    const footprintSum = (s: ReturnType<typeof splatFootprint>): number => {
        const h = 0.01; let sum = 0;
        for (let x = -s.drawR; x <= s.drawR; x += h) for (let y = -s.drawR; y <= s.drawR; y += h) {
            const d = Math.hypot(x, y);
            if (d < s.drawR) sum += s.footprintAt(d / s.drawR) * h * h;
        }
        return sum;
    };
    it('a splat at ≥ R_BLEND texels is the ray-masked ellipsoid alone (1 per covered texel)', () => {
        const s = splatFootprint(4);
        expect(R_BLEND).toBe(2 * R_MIN);
        expect(s.t).toBe(1);
        expect(s.drawR).toBe(4);
    });
    it('a smaller splat is drawn at R_MIN; its weights integrate to its true area (no popping)', () => {
        const s = splatFootprint(0.4);
        expect(s.drawR).toBe(R_MIN);
        expect(s.t).toBe(0);
        expect(footprintSum(s)).toBeCloseTo(Math.PI * 0.4 * 0.4, 2);
    });
    it("a flattened particle's footprint integrates to its true projected area, not its bounding disc's", () => {
        const s = splatFootprint(0.8, 0.8 / Math.sqrt(8));             // edge-on 2 × 2 × 0.25: area ÷ 8
        expect(footprintSum(s)).toBeCloseTo((Math.PI * 0.64) / 8, 2);
    });
    it('between R_MIN and R_BLEND the footprint fades into the masked splat: the centre never jumps, the total stays the area', () => {
        const centre = (r: number) => { const s = splatFootprint(r); return (1 - s.t) * s.footprintAt(0) + s.t * 1; };
        expect(centre(R_MIN - 1e-6)).toBeCloseTo(centre(R_MIN + 1e-6), 4);   // was 3 → 1
        expect(centre(R_BLEND - 1e-6)).toBeCloseTo(1, 4);
        for (const r of [1.6, 2.2, 2.9]) {
            const s = splatFootprint(r);
            expect(s.t).toBeGreaterThan(0); expect(s.t).toBeLessThan(1);
            expect(s.drawR).toBe(r);
            // Both parts hold the area π r² (the masked disc: 1 per texel), so any blend does.
            expect((1 - s.t) * footprintSum(s) + s.t * Math.PI * r * r).toBeCloseTo(Math.PI * r * r, 1);
        }
    });
    it("an ellipsoid's projected area and mean chord along the view (|G(x − c)| = 1): chord × area = its volume", () => {
        const sym = (a: number, b: number, c: number): [number, number, number, number, number, number] => [1 / a, 0, 0, 1 / b, 0, 1 / c];
        const sphere = ellipsoidProjection(sym(0.003, 0.003, 0.003), [0, 0, 1]);
        expect(sphere.area).toBeCloseTo(Math.PI * 0.003 ** 2, 12);
        expect(sphere.meanChord).toBeCloseTo((4 / 3) * 0.003, 12);
        const flat = sym(2, 2, 0.25);
        const faceOn = ellipsoidProjection(flat, [0, 0, 1]), edgeOn = ellipsoidProjection(flat, [1, 0, 0]);
        expect(faceOn.area).toBeCloseTo(Math.PI * 4, 9);
        expect(edgeOn.area).toBeCloseTo(Math.PI * 0.5, 9);                 // 8× less than the bounding disc
        const vol = (4 / 3) * Math.PI * 2 * 2 * 0.25;
        for (const e of [faceOn, edgeOn, ellipsoidProjection(flat, [0.6, 0, 0.8])]) expect(e.area * e.meanChord).toBeCloseTo(vol, 9);
        // Tilted 45° about x (a non-diagonal G): face-on along its short axis (0, −√½, √½), edge-on along x.
        const tilted: [number, number, number, number, number, number] = [0.5, 0, 0, 2.25, -1.75, 2.25];
        expect(ellipsoidProjection(tilted, [0, -Math.SQRT1_2, Math.SQRT1_2]).area).toBeCloseTo(Math.PI * 4, 9);
        expect(ellipsoidProjection(tilted, [1, 0, 0]).area).toBeCloseTo(Math.PI * 0.5, 9);
    });
    it('the opacity from coverage: α = 1 − e^(−c)', () => {
        expect(alphaFromCoverage(0)).toBe(0);
        expect(alphaFromCoverage(1)).toBeCloseTo(1 - Math.exp(-1), 12);
        expect(alphaFromCoverage(20)).toBeCloseTo(1, 6);
    });
    it('the opacity: the haze keeps 1 − e^(−c); a resolved drop covering the pixel is opaque; continuous in w', () => {
        for (const c of [0, 0.3, 1, 3]) expect(sprayAlpha(c, 0)).toBeCloseTo(alphaFromCoverage(c), 12);
        expect(sprayAlpha(1, 1)).toBe(1);                                   // was 0.63
        expect(sprayAlpha(0.5, 1)).toBeCloseTo(0.5, 12);                    // a drop's edge texel
        expect(sprayAlpha(3, 1)).toBe(1);
        expect(sprayAlpha(0.7, 0.5)).toBeCloseTo(0.5 * alphaFromCoverage(0.7) + 0.5 * 0.7, 12);
        expect(sprayAlpha(-1, 1)).toBe(0);
    });
    it("the drops' scattered light: the moon adds its own phase-weighted term, unshadowed (none when it is down)", () => {
        const base = { sun: 5, V: 0.8, muSun: 0.3, sky: 2, c: 1 };
        const noMoon = sprayScatter({ ...base, moon: 0, muMoon: 1 });
        expect(noMoon).toBeCloseTo(SCATTER_ALBEDO * (5 * 0.8 * sprayPhase(0.3, 1) + 2 / (2 * Math.PI)), 12);
        const back = sprayScatter({ ...base, moon: 1e-5, muMoon: 1 }) - noMoon;
        const front = sprayScatter({ ...base, moon: 1e-5, muMoon: -1 }) - noMoon;
        expect(back).toBeCloseTo(SCATTER_ALBEDO * 1e-5 * sprayPhase(1, 1), 15);   // the sun's shadow V does not apply
        expect(back).toBeGreaterThan(5 * front);
    });
    it('the phase function integrates to 1; backlit ≫ front-lit; dense spray more isotropic', () => {
        for (const c of [0, 1, 10]) {
            let s = 0; const n = 4000;
            for (let i = 0; i < n; i++) { const mu = -1 + (2 * (i + 0.5)) / n; s += sprayPhase(mu, c) * 2 * Math.PI * (2 / n); }
            expect(s).toBeCloseTo(1, 3);
        }
        expect(sprayPhase(1, 0) / sprayPhase(-1, 0)).toBeGreaterThan(20);
        expect(isotropicShare(10)).toBeGreaterThan(isotropicShare(0));
    });
    it('the surface weight: resolved drops or a dense sheet are liquid, loose sub-pixel drops haze (Review Focus 3)', () => {
        expect(surfaceWeight(5, 0)).toBe(1);
        expect(surfaceWeight(1e6, 0)).toBe(1);             // the camera in the spray
        expect(surfaceWeight(1, 0)).toBe(0);
        expect(surfaceWeight(1, 8)).toBe(1);
        const mid = surfaceWeight(2.75, 0);
        expect(mid).toBeGreaterThan(0);
        expect(mid).toBeLessThan(1);
    });
    it("the glint lobe keeps its energy across roughness; its peak falls as it widens, under the cap", () => {
        for (const a of [0.08, 0.2, 0.35]) {
            let e = 0; const n = 20000;
            for (let i = 0; i < n; i++) { const t = ((i + 0.5) / n) * (Math.PI / 2); e += glintLobe(Math.cos(t), a) * Math.cos(t) * Math.sin(t) * 2 * Math.PI * (Math.PI / 2 / n); }
            expect(e).toBeCloseTo(1, 2);
        }
        expect(glintLobe(1, 0.08)).toBeGreaterThan(glintLobe(1, 0.35));
        expect(glintScale(1, 1, 0.08)).toBeLessThanOrEqual(GLINT_CAP / Math.PI);
    });
    it("the shadow lookup (three's WebGPU convention): the light's axis at the map's centre; outside not inside (Review Focus 4)", () => {
        // The matrix three's renderer builds (LightShadow.updateMatrices, WebGPU: z kept in [0, 1]).
        const light = new DirectionalLight();
        light.position.set(0, 50, 0);
        light.updateMatrixWorld(); light.target.updateMatrixWorld();
        const cam = light.shadow.camera;
        Object.assign(cam, { left: -10, right: 10, top: 10, bottom: -10, near: 0.5, far: 100 });
        cam.coordinateSystem = WebGPUCoordinateSystem;
        cam.up.set(0, 0, -1);                            // looking straight down: a non-degenerate lookAt
        cam.updateProjectionMatrix();
        light.shadow.updateMatrices(light);
        const m = light.shadow.matrix;
        const c = shadowCoord(m, new Vector3(0, 0, 0));
        expect(c.u).toBeCloseTo(0.5, 6);
        expect(c.v).toBeCloseTo(0.5, 6);
        expect(c.inside).toBe(true);
        expect(shadowCoord(m, new Vector3(30, 0, 0)).inside).toBe(false);
    });
    it('the glint roughness: broad on the haze (w = 0), crisp on resolved drops (w = 1)', () => {
        expect(glintAlpha(0)).toBeCloseTo(0.35, 12);
        expect(glintAlpha(1)).toBeCloseTo(0.08, 12);
        expect(glintAlpha(0.5)).toBeCloseTo(0.215, 12);
    });
    it("the shadow map the spray compares against: none without one, none for a VSM map (no compare function)", () => {
        const light = new DirectionalLight();
        expect(comparableShadowMap(null)).toBeNull();
        expect(comparableShadowMap(light)).toBeNull();                      // no map rendered yet
        const depth = new DepthTexture(4, 4);
        (light.shadow as any).map = { depthTexture: depth };
        depth.compareFunction = null;                                       // three's VSM
        expect(comparableShadowMap(light)).toBeNull();
        depth.compareFunction = LessEqualCompare;                           // PCF
        expect(comparableShadowMap(light)).toBe(depth);
    });
    // Final review #1: three's WebGPU backend maps non-premultiplied AdditiveBlending to colour =
    // SrcAlpha·src + dst; the thickness pass's alpha carries coverage × depth, so every channel came out
    // scaled by it (coverage × depth, a haze "depth" of ≈ 1/weight). A plain sum: One / One on both.
    it('the thickness pass sums its channels as written (One / One, colour and alpha)', () => {
        expect(THICKNESS_BLEND.blending).toBe(CustomBlending);
        expect([THICKNESS_BLEND.blendSrc, THICKNESS_BLEND.blendDst, THICKNESS_BLEND.blendSrcAlpha, THICKNESS_BLEND.blendDstAlpha]).toEqual([OneFactor, OneFactor, OneFactor, OneFactor]);
    });
    // Final review #2: a haze pixel (no surface there or around) got normalize(cross(−vp, −vp)) = NaN.
    it('the normal falls back to facing the camera without a surface or with a degenerate cross product', () => {
        expect(safeSprayNormal([0, 0, 0], true)).toEqual([0, 0, 1]);
        expect(safeSprayNormal([1, 2, 2], false)).toEqual([0, 0, 1]);
        const n = safeSprayNormal([0, 3, 4], true);
        expect(n[0]).toBeCloseTo(0, 12); expect(n[1]).toBeCloseTo(0.6, 12); expect(n[2]).toBeCloseTo(0.8, 12);
    });
    it("the spray look's coverage scale: opacity everywhere, × haze where drops are sub-pixel (w = 0)", () => {
        expect(sprayCoverageScale(0.7, 0.3, 1)).toBeCloseTo(0.7, 12);
        expect(sprayCoverageScale(0.7, 0.3, 0)).toBeCloseTo(0.21, 12);
        expect(sprayCoverageScale(0.7, 0.3, 0.5)).toBeCloseTo(0.7 * 0.65, 12);
        expect(sprayCoverageScale(1, 1, 0.2)).toBe(1);
    });
});
