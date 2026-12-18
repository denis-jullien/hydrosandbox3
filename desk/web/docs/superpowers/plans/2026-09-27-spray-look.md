# The Spray Look Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the strut spray reads as lit, mostly transparent water — a clear sheet at the strut, drops
that glow when backlit and darken in shade, a soft haze at a distance, never glitter — and its
landing bubbles stay a faint tint.

**Architecture:** the thickness pass gains a coverage channel (sub-pixel drops drawn at a minimum
footprint weighted by their true area) and a coverage-weighted depth; the composite blends the spray
over the scene by α = 1 − e^(−coverage), lights it at its world position (takram's illuminance or the
Classic sky's uniforms, the sun's shadow map, a droplet phase function), fades the clear-water look to
a haze by drop size and density, and uses a normalised, capped glint. The optics live in one pure
module with TSL mirrors; the skies publish their sun (shadow) and the Classic light through hooks.

**Tech Stack:** Svelte 5, three.js r186 WebGPU with TSL, vitest.

**Spec:** `docs/superpowers/specs/2026-09-27-spray-look-design.md`

## Global Constraints

- Branch `beauty`; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- three r186 (`three/tsl`, `three/webgpu`); Svelte 5: run the Svelte MCP autofixer on every changed
  `.svelte` file until it reports no issues.
- The particle simulation, the depth splat and its narrow-range filter, the spray / foam levels and
  the composite's place in the render pipeline stay as they are.
- Constants (spec): R_MIN = 1.5 thickness texels (the spec's 0.75 corrected here, see Task 3's note);
  α = 1 − e^(−coverage); HG g = 0.7, isotropic share 0.3 + 0.5·(1 − e^(−coverage/2)); albedo 0.9;
  the sky term E_sky / 2π (the spec's 4π corrected: sky light arrives over the upper half); surface
  weight max(smoothstep(1.5, 4, s_px), smoothstep(2, 6, coverage)), D0 = 5 mm; glint α_g
  mix(0.35, 0.08, w), cap 4 · E_sun / π; `BUBBLE_PER_KG` 0.3, `LANDING_B_MAX` 0.45.
- Tests: `npx vitest run` all green; `npx svelte-check --threshold error` only the pre-existing errors
  (`src/lib/plugins/uplot-zoom.ts`, `src/lib/components/Ranger.svelte`); never during captures.
- The dev server runs on port 5174 (do not start or stop it). Captures use the scratchpad harness:
  `cd <scratchpad> && BASE=http://localhost:5174 HEADFUL=1 node shoot.cjs x <steps>.cjs`.
- Shell commands run without `rtk`.
- Every commit ends with:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb
  ```

## Review Focus

1. **Night (the sun below the horizon):** takram's direct light ≈ 0 — the spray is only sky-lit (dim),
   no glow, no glint — Task 5's GPU check at night.
2. **A sky switch mid-session (Atmosphere ↔ Classic):** the shadow hook swaps lights; the composite
   swaps the shadow texture (or the placeholder, visibility 1) without validation errors; Classic lights
   the spray from its uniforms — Task 5's GPU check switches skies.
3. **The camera close to or inside the spray:** the drop size in pixels is huge (w = 1), the haze depth
   is guarded (coverage floor), nothing divides by zero — Task 2's surface-weight test at large s_px
   and Task 5's close capture.
4. **No shadow map yet (the first frames) or the spray outside the shadow box:** visibility 1 — Task 2's
   shadow-lookup test (outside → not inside) and the placeholder path in Task 5.
5. **A window resize:** the thickness target (rendered into every frame) and the shadow texel follow —
   Task 5's GPU check resizes the viewport.

## File Structure

- `src/lib/sim/effects/trail/params.ts`, `sources.ts`, `trailField.ts` — the landing cap.
- `src/lib/sim/effects/fluid/sprayOptics.ts` (new) — the pure optics, their TSL mirrors, the hooks
  (`sunShadow`, `classicSprayLight`).
- `src/lib/sim/effects/fluid/surface.ts` — the thickness pass's coverage; the composite.
- `src/lib/sim/components/AtmosphereSky.svelte`, `ClassicSky.svelte` — publish the hooks.
- `src/lib/sim/components/WaterEffects.svelte` — `__wake.surface` for the readback checks.
- `README.md` — the spray sentence.

---

### Task 1: Fainter landing bubbles

**Files:**
- Modify: `src/lib/sim/effects/trail/params.ts` (`BUBBLE_PER_KG`), `sources.ts`, `trailField.ts`
  (the landing line)
- Test: `src/lib/sim/effects/trail/sources.test.ts`

**Interfaces:**
- Produces: `LANDING_B_MAX` = 0.45; `landedBubbles(B: number, landed: number): number`.

- [ ] **Step 1: Write the failing tests** — in `sources.test.ts` add `landedBubbles` to the `./sources`
  import, change the landings test's expectation and title, and add a test:

```ts
    it('landings: bubbles 0.3 / kg / m² and ripples, no foam (spray leaves no lasting white)', () => {
        const d = landingDeposits(0.01, 0.05);
        expect(d.bubbles).toBeCloseTo((0.3 * 0.01) / 0.0025, 9);
        expect(d.ripple).toBeCloseTo((9 * 0.01) / 0.0025, 9);
        expect('foam' in d).toBe(false);
    });
    it('landings raise the bubbles at most to 0.45 (below the white core); a streak above it is kept', () => {
        expect(landedBubbles(0, 10)).toBe(0.45);
        expect(landedBubbles(0.1, 0.2)).toBeCloseTo(0.3, 12);
        expect(landedBubbles(0.9, 1)).toBe(0.9);
    });
```

- [ ] **Step 2: Run them to verify they fail**

Run: `npx vitest run src/lib/sim/effects/trail/sources.test.ts`
Expected: FAIL — `landedBubbles` is not a function; `d.bubbles` 2.4 against 1.2.

- [ ] **Step 3: Implement** — `params.ts`: `export const BUBBLE_PER_KG = 0.3;` and after it

```ts
/** The landings raise the bubbles at most to this, below the white core's 0.6: a landing patch is a
 *  light tint; the core stays the streak's alone. */
export const LANDING_B_MAX = 0.45;
```

  `sources.ts`: add `LANDING_B_MAX` to the params import and

```ts
/** The bubbles after a landing deposit: raised at most to LANDING_B_MAX, a higher streak kept. */
export const landedBubbles = (B: number, landed: number): number => Math.max(B, Math.min(B + landed, LANDING_B_MAX));
```

  `trailField.ts`: add `LANDING_B_MAX` to the params import and replace `B.addAssign(landed);` with
  `B.assign(max(B, min(B.add(landed), LANDING_B_MAX)));   // landedBubbles`.

- [ ] **Step 4: Run them to verify they pass**

Run: `npx vitest run src/lib/sim/effects/trail/`
Expected: PASS.

- [ ] **Step 5: GPU check** — `steps-look-rb2.cjs` (`SPRAY=1 QS='?wakeprof'`) and a capture from above.
Expected: no console errors; F = 0; landing patches a faint tint (no white dots away from the streaks).

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/effects/trail/params.ts src/lib/sim/effects/trail/sources.ts src/lib/sim/effects/trail/sources.test.ts src/lib/sim/effects/trail/trailField.ts
git commit -m "trail: landing bubbles halved and capped below the white core (a faint tint)"
```

### Task 2: The spray optics module

**Files:**
- Create: `src/lib/sim/effects/fluid/sprayOptics.ts`
- Test: `src/lib/sim/effects/fluid/sprayOptics.test.ts`

**Interfaces:**
- Produces (pure): `R_MIN`, `footprint(u)`, `splatFootprint(rPx): { drawR; weightAt(u); masked }`,
  `alphaFromCoverage(c)`, `hg(mu, g)`, `PHASE_G`, `isotropicShare(c)`, `sprayPhase(mu, c)`,
  `SCATTER_ALBEDO`, `D_DROP`, `surfaceWeight(sPx, c)`, `glintLobe(cosH, alpha)`, `GLINT_CAP`,
  `glintScale(F, cosH, alpha)`, `shadowCoord(m: Matrix4, p: Vector3): { u; v; z; inside }`,
  `classicLight(color, intensity): { direct; indirect }`.
- Produces (TSL): `tslFootprint(u)`, `tslAlpha(c)`, `tslSprayPhase(mu, c)`, `tslSurfaceWeight(sPx, c)`,
  `tslGlintScale(F, cosH, w)`, `tslShadowCoord(M, pW)` (vec3: u, v, z).
- Produces (hooks): `sunShadow: { light: DirectionalLight | null }`,
  `classicSprayLight: { direct: uniform(Vector3); indirect: uniform(Vector3) }`.

- [ ] **Step 1: Write the failing tests** — `sprayOptics.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { Matrix4, OrthographicCamera, Vector3, WebGPUCoordinateSystem } from 'three';
import {
    GLINT_CAP, R_MIN, alphaFromCoverage, classicLight, glintLobe, glintScale, isotropicShare, shadowCoord,
    splatFootprint, sprayPhase, surfaceWeight,
} from './sprayOptics';

describe('the spray optics (spec §1–3)', () => {
    it('a splat at ≥ R_MIN texels covers 1 per texel inside it (the ray mask)', () => {
        const s = splatFootprint(3);
        expect(s.drawR).toBe(3);
        expect(s.masked).toBe(true);
        expect(s.weightAt(0.5)).toBe(1);
        expect(s.weightAt(1.2)).toBe(0);
    });
    it('a smaller splat is drawn at R_MIN; its weights integrate to its true area (no popping)', () => {
        const r = 0.4, s = splatFootprint(r), h = 0.01;
        expect(s.drawR).toBe(R_MIN);
        expect(s.masked).toBe(false);
        let sum = 0;
        for (let x = -R_MIN; x <= R_MIN; x += h) for (let y = -R_MIN; y <= R_MIN; y += h) {
            const d = Math.hypot(x, y);
            if (d < R_MIN) sum += s.weightAt(d / R_MIN) * h * h;
        }
        expect(sum).toBeCloseTo(Math.PI * r * r, 2);
    });
    it('the opacity from coverage: α = 1 − e^(−c)', () => {
        expect(alphaFromCoverage(0)).toBe(0);
        expect(alphaFromCoverage(1)).toBeCloseTo(1 - Math.exp(-1), 12);
        expect(alphaFromCoverage(20)).toBeCloseTo(1, 6);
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
        const cam = new OrthographicCamera(-10, 10, 10, -10, 0.5, 100);
        cam.coordinateSystem = WebGPUCoordinateSystem;
        cam.position.set(0, 50, 0); cam.up.set(0, 0, -1); cam.lookAt(0, 0, 0);
        cam.updateMatrixWorld(); cam.updateProjectionMatrix();
        const bias = new Matrix4().set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 1, 0, 0, 0, 0, 1);
        const m = bias.multiply(cam.projectionMatrix).multiply(cam.matrixWorldInverse);
        const c = shadowCoord(m, new Vector3(0, 0, 0));
        expect(c.u).toBeCloseTo(0.5, 6);
        expect(c.v).toBeCloseTo(0.5, 6);
        expect(c.inside).toBe(true);
        expect(shadowCoord(m, new Vector3(30, 0, 0)).inside).toBe(false);
    });
    it("the Classic sky's spray light: its sun, and a sky share tinted blue", () => {
        const l = classicLight([1, 0.9, 0.8], 3);
        expect(l.direct).toEqual([3, 2.7, 2.4].map((v) => expect.closeTo(v, 12)));
        expect(l.indirect).toEqual([0.55 * 0.75, 0.7 * 0.75, 1 * 0.75].map((v) => expect.closeTo(v, 12)));
    });
});
```

- [ ] **Step 2: Run them to verify they fail**

Run: `npx vitest run src/lib/sim/effects/fluid/sprayOptics.test.ts`
Expected: FAIL — cannot resolve `./sprayOptics`.

- [ ] **Step 3: Implement** — `sprayOptics.ts`:

```ts
// The spray's optics (spec 2026-09-27-spray-look-design.md): a splat's pixel coverage and the opacity
// from it, the droplets' phase function, the surface weight between the clear-water look and the lit
// haze, the glint lobe, the shadow lookup — pure, with the TSL mirrors the fluid composite and the
// thickness pass use — and the hooks the skies fill each frame.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector3, Vector4, type DirectionalLight, type Matrix4 } from 'three';
import { exp, float, max, min, mix, pow, smoothstep, uniform, vec3, vec4 } from 'three/tsl';

/** The smallest splat radius in thickness texels: smaller drops are drawn at it with their true area as
 *  the weight — a stable faint smudge instead of a pixel popping in and out, and wide enough (≈ 7 texel
 *  centres) for the footprint's sum to hold as the drop moves. */
export const R_MIN = 1.5;
/** The smooth footprint k(u) = (1 − u²)² on u ∈ [0, 1]; its integral over the disc of radius R is πR²/3. */
export const footprint = (u: number): number => (u >= 1 ? 0 : (1 - u * u) ** 2);
/** A splat of projected radius rPx (thickness texels): the radius it is drawn at and its weight per
 *  fragment at the normalised distance u — its fragments sum to its area π·rPx² (texel units). */
export function splatFootprint(rPx: number): { drawR: number; weightAt: (u: number) => number; masked: boolean } {
    if (rPx >= R_MIN) return { drawR: rPx, weightAt: (u) => (u < 1 ? 1 : 0), masked: true };
    const scale = 3 * (rPx / R_MIN) ** 2;
    return { drawR: R_MIN, weightAt: (u) => scale * footprint(u), masked: false };
}
export const alphaFromCoverage = (c: number): number => 1 - Math.exp(-Math.max(0, c));

/** Henyey–Greenstein (1/sr). */
export const hg = (mu: number, g: number): number => (1 - g * g) / (4 * Math.PI * Math.pow(1 + g * g - 2 * g * mu, 1.5));
export const PHASE_G = 0.7;
/** Dense spray scatters many times: more isotropic, whiter. */
export const isotropicShare = (c: number): number => 0.3 + 0.5 * (1 - Math.exp(-Math.max(0, c) / 2));
/** The droplets' phase function; μ = −sunDir · toCamera (1: looking at the sun through the spray). */
export const sprayPhase = (mu: number, c: number): number => {
    const s = isotropicShare(c);
    return (1 - s) * hg(mu, PHASE_G) + s / (4 * Math.PI);
};
export const SCATTER_ALBEDO = 0.9;
/** The drops' nominal diameter (m): the fluid's particle size. */
export const D_DROP = 0.005;

const smooth = (a: number, b: number, x: number): number => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
/** 1: the clear-water look (resolved drops, sPx px wide, or a dense sheet), 0: the lit haze. */
export const surfaceWeight = (sPx: number, c: number): number => Math.max(smooth(1.5, 4, sPx), smooth(2, 6, c));
/** Normalised Blinn-Phong D = (m + 2)/(2π)·cosH^m, m = 2/α² − 2 (∫ D cos θ dω = 1). */
export const glintLobe = (cosH: number, alpha: number): number => {
    const m = 2 / (alpha * alpha) - 2;
    return ((m + 2) / (2 * Math.PI)) * Math.pow(Math.max(0, cosH), m);
};
export const GLINT_CAP = 4;
/** The glint's radiance per unit sun illuminance: F · D / 4, capped at GLINT_CAP / π. */
export const glintScale = (F: number, cosH: number, alpha: number): number => Math.min((F * glintLobe(cosH, alpha)) / 4, GLINT_CAP / Math.PI);

/** A world point in the sun's shadow map, as three's ShadowNode reads it (WebGPU: z in [0, 1], v flipped). */
export function shadowCoord(m: Matrix4, p: Vector3): { u: number; v: number; z: number; inside: boolean } {
    const q = new Vector4(p.x, p.y, p.z, 1).applyMatrix4(m);
    const u = q.x / q.w, v = 1 - q.y / q.w, z = q.z / q.w;
    return { u, v, z, inside: u >= 0 && u <= 1 && v >= 0 && v <= 1 && z <= 1 };
}

/** The Classic sky's spray light: its sun (colour × intensity) and a blue sky share of it. */
export const CLASSIC_SKY: [number, number, number] = [0.55, 0.7, 1.0];
export const CLASSIC_SKY_SHARE = 0.25;
export function classicLight(color: [number, number, number], intensity: number): { direct: [number, number, number]; indirect: [number, number, number] } {
    return {
        direct: [color[0] * intensity, color[1] * intensity, color[2] * intensity],
        indirect: CLASSIC_SKY.map((c) => c * intensity * CLASSIC_SKY_SHARE) as [number, number, number],
    };
}

// ── TSL mirrors ──
export const tslFootprint = (u: any): any => { const t: any = float(1).sub(u.mul(u)).max(0); return t.mul(t); };
export const tslAlpha = (c: any): any => float(1).sub(exp(c.max(0).negate()));
const tslHg = (mu: any, g: number): any => float((1 - g * g) / (4 * Math.PI)).div(pow(float(1 + g * g).sub(mu.mul(2 * g)), 1.5));
export const tslSprayPhase = (mu: any, c: any): any => {
    const s: any = float(0.3).add(float(0.5).mul(float(1).sub(exp(c.max(0).mul(-0.5)))));
    return mix(tslHg(mu, PHASE_G), float(1 / (4 * Math.PI)), s);
};
export const tslSurfaceWeight = (sPx: any, c: any): any => max(smoothstep(1.5, 4, sPx), smoothstep(2, 6, c));
export const tslGlintScale = (F: any, cosH: any, w: any): any => {
    const a: any = mix(float(0.35), float(0.08), w);
    const m: any = float(2).div(a.mul(a)).sub(2);
    const D: any = m.add(2).div(2 * Math.PI).mul(pow(cosH.max(0), m));
    return min(F.mul(D).div(4), GLINT_CAP / Math.PI);
};
export const tslShadowCoord = (M: any, pW: any): any => {
    const c: any = M.mul(vec4(pW, 1));
    const q: any = c.xyz.div(c.w);
    return vec3(q.x, q.y.oneMinus(), q.z);
};

// ── Hooks the active sky fills each frame ──
/** The sky's sun, whose shadow map darkens the spray (null: none — the spray counts as lit). */
export const sunShadow: { light: DirectionalLight | null } = { light: null };
/** The Classic sky's spray light (takram's illuminance lights it under the Atmosphere sky). */
export const classicSprayLight = { direct: uniform(new Vector3(8, 8, 8)), indirect: uniform(new Vector3(3, 3, 3)) };
```

- [ ] **Step 4: Run them to verify they pass**

Run: `npx vitest run src/lib/sim/effects/fluid/sprayOptics.test.ts`
Expected: PASS (8 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/effects/fluid/sprayOptics.ts src/lib/sim/effects/fluid/sprayOptics.test.ts
git commit -m "spray: the optics module (coverage, phase function, surface weight, glint, shadow lookup; hooks)"
```

### Task 3: Coverage in the thickness pass

**Files:**
- Modify: `src/lib/sim/effects/fluid/surface.ts` (the constructor's thickness sprite ≈ lines 76-95;
  the render targets' filtering ≈ line 55)
- Modify: `src/lib/sim/components/WaterEffects.svelte` (`__wake.surface`)

**Interfaces:**
- Consumes: `R_MIN`, `tslFootprint` (Task 2).
- Produces: the thickness target's channels r = chord · weight, g = aerated chord · weight, b = coverage
  (weight), a = coverage × view depth; linear filtering on it.

Note (spec correction, ledger it as a ruling): R_MIN is 1.5 thickness texels, not the spec's 0.75 — a
0.75-texel footprint covers 1–4 texel centres and its sum still jumps as the drop moves.

- [ ] **Step 1: The splat** — in the constructor, after `const size = …;` and `centreView`, replace the
  thickness material block (`const tm = new SpriteNodeMaterial(…` through `this.thickScene.add(this.sprite(tm));`) with:

```ts
        // Coverage (spec §1): a splat's radius in thickness texels (half resolution); sub-pixel drops drawn
        // at R_MIN with their true area as the weight (sprayOptics.splatFootprint).
        const zc: any = centreView.z.negate().max(1e-3);
        const rPx: any = gb.z.mul(this.u.pxPerM).div(zc).mul(0.5);
        const small: any = rPx.lessThan(R_MIN);
        const drawSize: any = select(small, float(4 * R_MIN).mul(zc).div(this.u.pxPerM), size);
        const tquad = cameraProjectionMatrix.mul(vec4(centreView.add(vec3(positionGeometry.xy.mul(drawSize) as any, 0)), 1));
        const tm = new SpriteNodeMaterial({ depthTest: false, depthWrite: false, transparent: true, blending: AdditiveBlending });
        tm.name = 'FluidThickness';
        tm.vertexNode = tquad;
        const uq: any = uv().mul(2).sub(1).length();
        tm.maskNode = select(small, uq.lessThan(1), hit);
        const wt: any = select(small, float(3).mul(rPx.div(R_MIN).pow(2)).mul(tslFootprint(uq)), float(1));
        const ch: any = select(small, gb.z.mul(4 / 3), chord);
        const aer = float(1).sub(smoothstep(6, 22, gb.w)).mul(0.35).add(0.15);
        tm.colorNode = vec4(ch.mul(wt), ch.mul(aer).mul(wt), wt, wt.mul(select(small, zc, depth)));
        this.thickScene.add(this.sprite(tm));
```

  Add `uv` to the `three/tsl` import and `import { R_MIN, tslFootprint } from './sprayOptics';`. After
  the render targets' filter loop add
  `this.thickRT.texture.minFilter = this.thickRT.texture.magFilter = LinearFilter;` (import
  `LinearFilter` from `three`).

- [ ] **Step 2: The readback hook** — in `WaterEffects.svelte`'s `__wake` object add
  `surface: () => surface,` after `trail: () => trail,`. Run the Svelte autofixer on it.

- [ ] **Step 3: Tests and type check**

Run: `npx vitest run src/lib/sim/effects/` then `npx svelte-check --threshold error`
Expected: all pass; only the pre-existing svelte-check errors.

- [ ] **Step 4: GPU check** — with `QS='?wakeprof'`, cruise with spray 100 % on High, then read back the
  thickness target: `const s = __wake.surface(), rt = s.thickRT; const d = await __wake.gpu.readRenderTargetPixelsAsync(rt, 0, 0, rt.width, rt.height);`
  and report the maxima and the count of texels with b > 0.01, and b's median over those.
Expected: no console errors; b > 0 where the spray is, fractional (< 1) on its loose fringes; a / b a
plausible depth (metres to the spray).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/effects/fluid/surface.ts src/lib/sim/components/WaterEffects.svelte
git commit -m "spray: coverage and coverage-weighted depth in the thickness pass (sub-pixel drops at R_MIN weighted by their area), linear filtering"
```

### Task 4: The skies publish their sun and the Classic light

**Files:**
- Modify: `src/lib/sim/components/AtmosphereSky.svelte` (a per-frame task; onDestroy)
- Modify: `src/lib/sim/components/ClassicSky.svelte` (the sun effect ≈ lines 90-107; the per-frame
  task ≈ line 141; onDestroy)

**Interfaces:**
- Consumes: `sunShadow`, `classicSprayLight`, `classicLight` (Task 2).

- [ ] **Step 1: Atmosphere** — import `{ sunShadow } from '$lib/sim/effects/fluid/sprayOptics'`; in the
  per-frame `useTask((delta) => { … })` (line ≈ 168) add `sunShadow.light = light;` at its start; in
  `onDestroy` add `if (sunShadow.light === light) sunShadow.light = null;`.

- [ ] **Step 2: Classic** — import `{ classicLight, classicSprayLight, sunShadow } from '$lib/sim/effects/fluid/sprayOptics'`;
  in the sun `$effect`, inside `if (dirLight) { … }` after the intensity line add:

```ts
            const sl = classicLight([color[0], color[1], color[2]], intensity * SUN_INTENSITY);
            classicSprayLight.direct.value.fromArray(sl.direct);
            classicSprayLight.indirect.value.fromArray(sl.indirect);
```

  in the per-frame `useTask`, after `if (!target || !dirLight) return;` add `sunShadow.light = dirLight;`;
  in `onDestroy` add `if (sunShadow.light === dirLight) sunShadow.light = null;`. Run the Svelte
  autofixer on both files.

- [ ] **Step 3: Tests and type check**

Run: `npx vitest run` then `npx svelte-check --threshold error`
Expected: all pass; only the pre-existing svelte-check errors.

- [ ] **Step 4: Commit**

```bash
git add src/lib/sim/components/AtmosphereSky.svelte src/lib/sim/components/ClassicSky.svelte
git commit -m "skies: publish the sun (the spray's shadow) and the Classic sky's spray light"
```

### Task 5: The composite

**Files:**
- Modify: `src/lib/sim/effects/fluid/surface.ts` (fields; `composite`; `render`)

**Interfaces:**
- Consumes: Task 2's TSL mirrors and hooks; Task 3's thickness channels.

- [ ] **Step 1: The shadow inputs** — add to the class (imports: `DepthTexture, LessEqualCompare` from
  `three`; `sunShadow, classicSprayLight, tslAlpha, tslSprayPhase, tslSurfaceWeight, tslGlintScale, tslShadowCoord, SCATTER_ALBEDO, D_DROP`
  from `./sprayOptics`):

```ts
    /** The sun's shadow map (a 1×1 placeholder until one exists: visibility 1) and its matrix, read
     *  as three's ShadowNode reads them. */
    private readonly shadowPlaceholder = (() => { const t = new DepthTexture(1, 1); t.compareFunction = LessEqualCompare; return t; })();
    private readonly shadowTex: any = texture(this.shadowPlaceholder);
    private readonly shadow = {
        on: uniform(0), bias: uniform(0), texel: uniform(1 / 1024),
        matrix: uniform(new Matrix4()).onRenderUpdate(() => { const L = sunShadow.light; if (L) this.shadow.matrix.value.copy(L.shadow.matrix); }),
    };

    /** The sun's visibility at a world point: 4 compared taps; 1 without a map or outside it. */
    private sunVisibility(pW: any): any {
        const c: any = tslShadowCoord(this.shadow.matrix, pW);
        const z: any = c.z.add(this.shadow.bias);
        const t: any = this.shadow.texel;
        const tap = (dx: number, dy: number): any => this.shadowTex.sample(c.xy.add(vec2(dx, dy).mul(t))).compare(z);
        const pcf: any = tap(-0.5, -0.5).add(tap(0.5, -0.5)).add(tap(-0.5, 0.5)).add(tap(0.5, 0.5)).mul(0.25);
        const inside: any = c.x.greaterThanEqual(0).and(c.x.lessThanEqual(1)).and(c.y.greaterThanEqual(0)).and(c.y.lessThanEqual(1)).and(c.z.lessThanEqual(1));
        return mix(float(1), select(inside, pcf, float(1)), this.shadow.on);
    }
```

  and in `render()` after `this.syncCamera(…)`:

```ts
        const L = sunShadow.light, map: any = L?.shadow?.map?.depthTexture ?? null;
        this.shadowTex.value = map ?? this.shadowPlaceholder;
        this.shadow.on.value = map ? 1 : 0;
        if (L) { this.shadow.bias.value = L.shadow.bias; this.shadow.texel.value = 1 / L.shadow.mapSize.width; }
```

  and dispose the placeholder in `dispose()`.

- [ ] **Step 2: The composite** — replace the body of `composite()`'s `Fn(() => { … })` from
  `const d0 = sm.sample(screenUV).r;` to its end with:

```ts
            const d0 = sm.sample(screenUV).r;
            const cov = tex.b;
            // The spray's depth: its smoothed surface, else its drops' coverage-weighted depth (the haze).
            const dS = select(d0.greaterThan(0), d0, tex.a.div(cov.max(1e-6)));
            const ray = getViewPosition(screenUV, float(0.5), this.u.projInv);
            const vp = ray.mul(dS.div(ray.z.negate().max(1e-6)));
            const t = this.u.texel;
            // Normals from one-sided differences of the surface, the smaller depth step on each axis.
            let ddx: any = viewAt(screenUV.add(vec2(t.x, 0))).sub(vp);
            const ddx2 = vp.sub(viewAt(screenUV.sub(vec2(t.x, 0))));
            ddx = select(abs(ddx.z).greaterThan(abs(ddx2.z)), ddx2, ddx);
            let ddy: any = viewAt(screenUV.add(vec2(0, t.y))).sub(vp);
            const ddy2 = vp.sub(viewAt(screenUV.sub(vec2(0, t.y))));
            ddy = select(abs(ddy.z).greaterThan(abs(ddy2.z)), ddy2, ddy);
            let n: any = normalize(cross(ddx, ddy));
            n = select(n.z.lessThan(0), n.negate(), n);
            const sceneZ = perspectiveDepthToViewZ(sceneDepth.sample(screenUV).r, this.u.near, this.u.far).negate();
            const inFront = cov.greaterThan(1e-4).and(dS.greaterThan(0)).and(dS.lessThan(sceneZ.sub(0.003))).and(this.u.on.greaterThan(0.5));
            const pW = this.u.camWorld.mul(vec4(vp, 1)).xyz;
            const light = this.illuminance ? this.illuminance(pW) : { direct: classicSprayLight.direct, indirect: classicSprayLight.indirect };
            const V = this.sunVisibility(pW);
            const w = tslSurfaceWeight(float(D_DROP).mul(this.u.pxPerM).div(dS.max(1e-3)), cov);
            // Clear water: the refracted background, the sky reflection, the glint (normalised, shadowed).
            const v = normalize(vp);
            const cosT = n.dot(v.negate()).clamp(0, 1);
            const F = float(0.02).add(float(0.98).mul(pow(float(1).sub(cosT), 5)));
            const skyRad = vec3(light.indirect).mul(1.3 / Math.PI);
            const nW = this.u.camWorld.mul(vec4(n, 0)).xyz.normalize();
            const vW = this.u.camWorld.mul(vec4(v, 0)).xyz.normalize();
            const hW = this.u.sunDir.sub(vW).normalize();
            const glint = vec3(light.direct).mul(V).mul(tslGlintScale(F, nW.dot(hW), w));
            const uvR = (screenUV.add(n.xy.mul(REFRACT).mul(vec2(1, -1))) as any).clamp(0.001, 0.999);
            const refr = sceneColor.sample(uvR).rgb.mul(exp(vec3(...ABSORB).mul(th).negate()));
            const liquid = mix(refr, skyRad.add(glint), F);
            // Scattering: the drops lit by the sun (shadowed, the phase function) and the sky's upper half.
            const mu = this.u.sunDir.negate().dot(vW.negate());
            const scatter = vec3(light.direct).mul(V).mul(tslSprayPhase(mu, cov)).add(vec3(light.indirect).mul(1 / (2 * Math.PI))).mul(SCATTER_ALBEDO);
            const aer = tex.g.div(th.max(1e-6)).clamp(0, 1);
            const spray = mix(scatter, liquid, w.mul(float(1).sub(aer)));
            return select(inFront, vec4(mix(vec3(color), spray, tslAlpha(cov)), 1), color);
```

  (the existing `sm`, `tex`, `th` and `viewAt` lines above stay).

- [ ] **Step 3: Tests and type check**

Run: `npx vitest run` then `npx svelte-check --threshold error`
Expected: all pass; only the pre-existing svelte-check errors.

- [ ] **Step 4: GPU check** — captures close and far at noon (`steps-spray.cjs`, `SUN=noon`), golden and
  night; the Review Focus: a sky switch (Graphics panel → Scene → Classic and back), a viewport resize
  (`page.setViewport`), a close capture.
Expected: no console errors (no validation of the compare sampler or the placeholder); the spray
translucent and lit (warm at golden, dim at night); far spray a soft haze, not specks; Classic lit.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/effects/fluid/surface.ts
git commit -m "spray: blended by coverage, lit where it is (takram or the Classic light, the sun's shadow, a droplet phase function), faded to a haze by drop size and density, a normalised capped glint"
```

### Task 6: Acceptance, sparkle, cost, README

**Files:**
- Modify: `README.md` (the spray sentence)

- [ ] **Step 1: Acceptance** — before (the plan's base commit, `git show <base>:src/lib/sim/effects/fluid/surface.ts`
  swapped in temporarily, then restored) and after, same views: noon, golden, backlit (camera facing
  the sun), each close and far; the Classic sky; the spray in the hull's shadow. Compose a sheet.
Expected: translucent, lit spray (glow when backlit, darker in the hull's shadow, warm at golden);
far spray a soft haze.

- [ ] **Step 2: The sparkle measure** — two consecutive frames of the far view (two screenshots 50 ms
  apart), mean absolute difference over the spray's region, before and after.
Expected: clearly lower after.

- [ ] **Step 3: Cost** — render GPU ms (median of 40, `?wakeprof`) with spray 100 %, before and after.
Expected: ≤ before + 0.3 ms.

- [ ] **Step 4: README** — in the spray sentence, after "Position Based Fluids", describe the render as
  "drawn as liquid: its opacity from the drops' pixel coverage, lit where it is (the sun's shadow, a
  droplet phase function: it glows backlit), a haze at a distance".

- [ ] **Step 5: Full suite and type check**

Run: `npx vitest run` then `npx svelte-check --threshold error`
Expected: all pass; only the pre-existing svelte-check errors.

- [ ] **Step 6: Commit**

```bash
git add README.md
git commit -m "README: the spray's look (coverage, lit where it is, a haze at a distance)"
```
