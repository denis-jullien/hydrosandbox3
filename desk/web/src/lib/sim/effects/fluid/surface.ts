// The ray–ellipsoid splat and the narrow-range filter are adapted from Particles4All
// (https://github.com/matsuoka-601/Particles4All) — Copyright (c) 2026 matsuoka-601, MIT License
// (see p4a/LICENSE-Particles4All).
// The fluid spray drawn as liquid (screen-space fluid rendering: van der Laan et al. 2009; Green,
// GDC 2010; after Particles4All). Before the frame: each particle's anisotropic ellipsoid (the
// sim's Yu & Turk pass) splats its linear view depth (ray–ellipsoid, anchor-relative, rays from the
// screen position — precise ~100 km from the world origin) and its chord (thickness, with an aerated
// share: isolated drops carry air, the young sheet is clear water); the depth is smoothed by
// Particles4All's narrow-range filter (Truong & Yuksel 2018, separable, twice). In the render
// pipeline (`fluidComposite`, before tone mapping): where that surface is in front of the scene —
// normals from its screen-space derivatives, Schlick Fresnel, takram's sky reflected with a sun glint,
// the scene behind refracted and absorbed (Beer–Lambert), the aerated share scattering white. The
// pipeline pass's camera* nodes are its quad camera: the scene camera's matrices come as uniforms.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Color, FloatType, HalfFloatType, LinearFilter, Matrix4, NearestFilter, NoBlending, RedFormat, Scene, Sprite, Vector2, Vector3, type Camera, type PerspectiveCamera } from 'three';
import { NodeMaterial, QuadMesh, RenderTarget, SpriteNodeMaterial, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, Loop, abs, cameraFar, cameraNear, cameraProjectionMatrix, cameraProjectionMatrixInverse, cameraViewMatrix, cameraWorldMatrix, cross, exp, float, getViewPosition, instanceIndex,
    int, max, min, mix, normalize, perspectiveDepthToViewZ, positionGeometry, pow, screenUV, select, smoothstep, texture, uniform, uv, vec2, vec3, vec4,
} from 'three/tsl';
import { perspectiveDepth } from '$lib/sim/depthBuffer';
import type { FluidSim } from './fluid';
import { createSunShadowSampler } from '../sunShadowSampler';
import {
    D_DROP, R_BLEND, R_MIN, SCATTER_ALBEDO, THICKNESS_BLEND, sprayLook, tslFootprint, tslGlintScale, tslSafeNormal, tslSprayAlpha,
    tslEllipsoidProjection, tslSprayPhase, tslSurfaceWeight,
} from './sprayOptics';

/** takram's sun / sky illuminance at a world point (TSL), from the atmosphere runtime, and the moon's
 *  (its direct illuminance there and its world direction). */
export type Illuminance = (pointWorld: any) => { direct: any; indirect: any; moon?: any; moonDir?: any };

/** The active fluid surface, composited by the render pipeline. */
export const fluidComposite: { surface: FluidSurface | null } = { surface: null };

/** Water absorption (1/m) and the refraction offset (uv per unit normal). */
const ABSORB = [0.45, 0.09, 0.06] as const;
const REFRACT = 0.012;

/** Narrow-range filter parameters in the particle radius (Particles4All). */
const FILTER = { sigma: 0.71, delta: 8.6, mu: 1.04 };

export class FluidSurface {
    readonly u = {
        texel: uniform(new Vector2(1, 1)), dir: uniform(new Vector2(1, 0)), pxPerM: uniform(1000), sunDir: uniform(new Vector3(0, 1, 0)),
        projInv: uniform(new Matrix4()), camWorld: uniform(new Matrix4()), camPos: uniform(new Vector3()), near: uniform(0.1), far: uniform(1000),
        /** The camera relative to the sim's anchor (subtracted in double precision on the CPU). */
        camRel: uniform(new Vector3()),
        /** 1 while the spray shows (toggled without rebuilding the render pipeline). */
        on: uniform(1),
    };
    private readonly depthScene = new Scene();
    private readonly thickScene = new Scene();
    // The splat depth and the filter's ping-pong: one float channel each (written vec4(d, 0, 0, 1), read .r)
    // — a quarter of the bandwidth of RGBA for five full-resolution passes.
    private readonly depthRT = new RenderTarget(1, 1, { type: FloatType, format: RedFormat, depthBuffer: true });
    private readonly tmpRT = new RenderTarget(1, 1, { type: FloatType, format: RedFormat, depthBuffer: false });
    private readonly smoothRT = new RenderTarget(1, 1, { type: FloatType, format: RedFormat, depthBuffer: false });
    private readonly thickRT = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });
    private readonly filters: QuadMesh[] = [];
    private readonly materials: NodeMaterial[] = [];
    /** The sun's shadow map as a visibility (effects/sunShadowSampler.ts). */
    private readonly sun = createSunShadowSampler();

    constructor(private readonly sim: FluidSim, private readonly illuminance: Illuminance) {
        for (const rt of [this.depthRT, this.tmpRT, this.smoothRT, this.thickRT]) {
            rt.texture.minFilter = rt.texture.magFilter = NearestFilter;
            rt.texture.generateMipmaps = false;
        }
        // The coverage is read bilinearly: soft spray edges from the half-resolution target.
        this.thickRT.texture.minFilter = this.thickRT.texture.magFilter = LinearFilter;
        const p0: any = sim.pos.toAttribute();
        // The particle's ellipsoid: G rows, bounding radius, neighbour count.
        const ga: any = sim.nrm.element(instanceIndex.mul(2)).toVertexStage();
        const gb: any = sim.nrm.element(instanceIndex.mul(2).add(1)).toVertexStage();
        const cRel: any = p0.xyz.toVertexStage();
        const G = (v: any): any => vec3(vec3(ga.x, ga.y, ga.z).dot(v), vec3(ga.y, ga.w, gb.x).dot(v), vec3(ga.z, gb.x, gb.y).dot(v));
        const alive = p0.w.greaterThan(0.5).and(gb.z.greaterThan(0));
        // Ray–ellipsoid |G (o + t d − c)| = 1 (Particles4All's hitEllipsoid).
        const rdv = getViewPosition(screenUV, float(0.5), cameraProjectionMatrixInverse).normalize();
        const rdw = cameraWorldMatrix.mul(vec4(rdv, 0)).xyz;
        const gd = G(rdw), go = G(this.u.camRel.sub(cRel));
        const A = gd.dot(gd), B = gd.dot(go).mul(2), C = go.dot(go).sub(1);
        const disc = B.mul(B).sub(A.mul(C).mul(4));
        const tHit = B.negate().sub(disc.max(0).sqrt()).div(A.mul(2).max(1e-12));
        const chord = disc.max(0).sqrt().div(A.max(1e-12));
        const hit = disc.greaterThan(0).and(tHit.greaterThan(0));
        const depth = tHit.mul(rdv.z.negate());
        const size = gb.z.mul(2.6).mul(select(alive, float(1), float(0)));
        // The billboard, camera-relative: the centre minus the camera (both anchor-relative, the camera
        // subtracted in double precision) rotated into view — three's float32 view × world matrices
        // cancel ~100 km offsets to millimetres, more than the quad's margin around the ellipsoid.
        const centreView = cameraViewMatrix.mul(vec4(p0.xyz.sub(this.u.camRel), 0)).xyz;
        const quad = cameraProjectionMatrix.mul(vec4(centreView.add(vec3(positionGeometry.xy.mul(size) as any, 0)), 1));
        const dm = new SpriteNodeMaterial({ depthTest: true, depthWrite: true, transparent: false, blending: NoBlending });
        dm.name = 'FluidDepth';
        dm.vertexNode = quad;
        dm.maskNode = hit;
        dm.colorNode = vec4(depth, 0, 0, 1);
        dm.depthNode = perspectiveDepth(depth.negate(), cameraNear, cameraFar);
        this.depthScene.add(this.sprite(dm));
        // Coverage (spec §1; sprayOptics.splatFootprint): the splat's bounding radius in thickness texels
        // (half resolution) and its true area along the view (the ellipsoid's projection: a flattened sheet
        // particle seen edge-on covers far less than its bounding disc). Its footprint, drawn at
        // max(R_MIN, rPx) and holding that area, fades into the ray-masked splat from R_MIN to R_BLEND.
        const zc: any = centreView.z.negate().max(1e-3);
        const toTex: any = this.u.pxPerM.div(zc).mul(0.5);
        const rPx: any = gb.z.mul(toTex);
        const detG: any = ga.x.mul(ga.w.mul(gb.y).sub(gb.x.mul(gb.x))).sub(ga.y.mul(ga.y.mul(gb.y).sub(gb.x.mul(ga.z)))).add(ga.z.mul(ga.y.mul(gb.x).sub(ga.w.mul(ga.z))));
        const proj = tslEllipsoidProjection(G(cRel.sub(this.u.camRel).normalize()), detG);
        const blend: any = smoothstep(R_MIN, R_BLEND, rPx);
        const drawR: any = rPx.max(R_MIN);
        const margin: any = select(blend.greaterThan(0), float(1.3), float(1));   // the ray mask's margin around the ellipsoid
        const drawSize: any = drawR.mul(margin).mul(2).div(toTex).mul(select(alive, float(1), float(0)));
        const tquad = cameraProjectionMatrix.mul(vec4(centreView.add(vec3(positionGeometry.xy.mul(drawSize) as any, 0)), 1));
        const tm = new SpriteNodeMaterial({ depthTest: false, depthWrite: false, transparent: true, ...THICKNESS_BLEND });
        tm.name = 'FluidThickness';
        tm.vertexNode = tquad;
        const uq: any = uv().mul(2).sub(1).length().mul(margin);                  // the distance / drawR
        tm.maskNode = select(blend.greaterThanEqual(1), hit, uq.lessThan(1).or(hit));
        const wFoot: any = float(3).mul(proj.rEff.mul(toTex).div(drawR).pow(2)).mul(tslFootprint(uq));
        const wMask: any = select(hit, float(1), float(0));
        const wt: any = mix(wFoot, wMask, blend);
        const chw: any = mix(proj.meanChord.mul(wFoot), chord.mul(wMask), blend);   // Σ = the particle's volume either way
        const aer = float(1).sub(smoothstep(6, 22, gb.w)).mul(0.35).add(0.15);
        tm.colorNode = vec4(chw, chw.mul(aer), wt, mix(wFoot.mul(zc), wMask.mul(depth), blend));
        this.thickScene.add(this.sprite(tm));
        // Narrow-range filter, separable: X then Y, twice (depth → tmp → smooth → tmp → smooth).
        for (const src of [this.depthRT, this.tmpRT, this.smoothRT]) {
            const m = new NodeMaterial();
            m.name = 'FluidNarrowRange';
            m.fragmentNode = this.narrowRange(src.texture);
            this.materials.push(m);
            this.filters.push(new QuadMesh(m));
        }
        this.materials.push(dm, tm);
    }

    private sprite(m: SpriteNodeMaterial): Sprite {
        const s = new Sprite(m);
        s.count = this.sim.count;
        s.frustumCulled = false;
        return s;
    }

    /** Truong & Yuksel's narrow-range filter along `u.dir` (Particles4All's separable mode): closer
     *  samples dropped with their mirror, farther / empty ones clamped μ behind the centre. */
    private narrowRange(src: any): any {
        const r = 0.5 * this.sim.spacing, SIGMA = FILTER.sigma * r, DELTA = FILTER.delta * r, MU = FILTER.mu * r;
        return Fn(() => {
            const d0 = texture(src, screenUV).r;
            const out = vec4(0, 0, 0, 1).toVar();
            If(d0.greaterThan(0), () => {
                const zi = d0.negate();
                const sigma = max(this.u.pxPerM.mul(SIGMA).div(d0), 0.5);
                const R = sigma.mul(3).min(32);
                const inv2s2 = float(1).div(sigma.mul(sigma).mul(2));
                const upP = zi.add(DELTA).toVar(), loP = zi.sub(DELTA).toVar();
                const upM = zi.add(DELTA).toVar(), loM = zi.sub(DELTA).toVar();
                const lowerClamp = zi.sub(MU);
                const sum = zi.toVar(), wsum = float(1).toVar();
                const fetch = (t: any): any => {
                    const d = texture(src, screenUV.add(this.u.dir.mul(this.u.texel).mul(t))).r;
                    return select(d.greaterThan(0), d.negate(), float(-1e4));
                };
                Loop({ start: int(1), end: int(33), condition: '<' }, ({ i: ti }: any) => {
                    const t = float(ti);
                    If(t.lessThanEqual(R), () => {
                        const zj = fetch(t).toVar(), zk = fetch(t.negate()).toVar();
                        const g = exp(t.mul(t).mul(inv2s2).negate());
                        const wj = g.toVar(), wk = g.toVar();
                        If(zj.greaterThan(upP), () => { wj.assign(0); wk.assign(0); })
                            .ElseIf(zj.lessThan(loP), () => { zj.assign(lowerClamp); })
                            .Else(() => { upP.assign(max(upP, zj.add(DELTA))); loP.assign(min(loP, zj.sub(DELTA))); });
                        If(zk.greaterThan(upM), () => { wk.assign(0); wj.assign(0); })
                            .ElseIf(zk.lessThan(loM), () => { zk.assign(lowerClamp); })
                            .Else(() => { upM.assign(max(upM, zk.add(DELTA))); loM.assign(min(loM, zk.sub(DELTA))); });
                        sum.addAssign(zj.mul(wj).add(zk.mul(wk)));
                        wsum.addAssign(wj.add(wk));
                    });
                });
                out.assign(vec4(sum.div(wsum).negate(), 0, 0, 1));
            });
            return out;
        })();
    }

    /** The liquid over `color` (the render pipeline's HDR colour) with `colorTexture` (the same colour
     *  as a texture: the refracted background, clouds and haze included) and the scene depth (occlusion). */
    composite(color: any, sceneColor: any, sceneDepth: any): any {
        return Fn(() => {
            const sm = texture(this.smoothRT.texture);
            const tex = texture(this.thickRT.texture, screenUV);
            const th = tex.r;
            const viewAt = (st: any): any => {
                const d = sm.sample(st).r;
                const ray = getViewPosition(st, float(0.5), this.u.projInv);
                return ray.mul(d.div(ray.z.negate().max(1e-6)));
            };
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
            let n: any = tslSafeNormal(cross(ddx, ddy), d0.greaterThan(0));
            n = select(n.z.lessThan(0), n.negate(), n);
            const sceneZ = perspectiveDepthToViewZ(sceneDepth.sample(screenUV).r, this.u.near, this.u.far).negate();
            const inFront = cov.greaterThan(1e-4).and(dS.greaterThan(0)).and(dS.lessThan(sceneZ.sub(0.003))).and(this.u.on.greaterThan(0.5));
            const pW = this.u.camWorld.mul(vec4(vp, 1)).xyz;
            const light = this.illuminance(pW);
            const V = this.sun.visibility(pW);
            const w = tslSurfaceWeight(float(D_DROP).mul(this.u.pxPerM).div(dS.max(1e-3)), cov);
            // Clear water: the refracted background, the sky reflection, the glint (normalised, shadowed).
            const v = normalize(vp);
            const cosT = n.dot(v.negate()).clamp(0, 1);
            const F = float(0.02).add(float(0.98).mul(pow(float(1).sub(cosT), 5)));
            const skyRad = vec3(light.indirect).mul(1.3 / Math.PI);
            const nW = this.u.camWorld.mul(vec4(n, 0)).xyz.normalize();
            const vW = this.u.camWorld.mul(vec4(v, 0)).xyz.normalize();
            const hW = this.u.sunDir.sub(vW).normalize();
            const glint = vec3(light.direct).mul(V).mul(tslGlintScale(F, nW.dot(hW), w)).mul(sprayLook.glint);
            const uvR = (screenUV.add(n.xy.mul(REFRACT).mul(vec2(1, -1))) as any).clamp(0.001, 0.999);
            const refr = sceneColor.sample(uvR).rgb.mul(exp(vec3(...ABSORB).mul(th).negate()));
            const liquid = mix(refr, skyRad.add(glint), F);
            // Scattering (sprayOptics.sprayScatter): the drops lit by the sun (shadowed) and the moon through
            // the phase function, and the sky's upper half.
            const mu = this.u.sunDir.negate().dot(vW.negate());
            const moonlit: any = light.moon ? vec3(light.moon).mul(tslSprayPhase(light.moonDir.negate().dot(vW.negate()), cov)) : vec3(0);
            const scatter = vec3(light.direct).mul(V).mul(tslSprayPhase(mu, cov)).add(moonlit).add(vec3(light.indirect).mul(1 / (2 * Math.PI))).mul(SCATTER_ALBEDO).mul(sprayLook.brightness);
            const aer = tex.g.div(th.max(1e-6)).clamp(0, 1);
            const spray = mix(scatter, liquid, w.mul(float(1).sub(aer)));
            // The spray look (sprayOptics.sprayCoverageScale): opacity, × haze where the drops are sub-pixel.
            const covLook = cov.mul(sprayLook.opacity.mul(mix(sprayLook.haze, float(1), w)));
            return select(inFront, vec4(mix(vec3(color), spray, tslSprayAlpha(covLook, w)), 1), color);
        })();
    }

    /** The sun's visibility at a world point: 4 compared taps; 1 without a map or outside it. */
    /** The scene camera's uniforms, from its world matrix refreshed now (nothing guarantees three
     *  refreshed it this frame before the fluid's passes: a stale one offsets the spray by a frame). */
    syncCamera(cam: PerspectiveCamera, viewHeight: number): void {
        cam.updateMatrixWorld();
        this.u.projInv.value.copy(cam.projectionMatrixInverse);
        this.u.camWorld.value.copy(cam.matrixWorld);
        this.u.camPos.value.setFromMatrixPosition(cam.matrixWorld);
        this.u.near.value = cam.near;
        this.u.far.value = cam.far;
        this.u.camRel.value.setFromMatrixPosition(cam.matrixWorld).sub(this.sim.anchor);
        this.u.pxPerM.value = viewHeight / (2 * Math.tan((cam.fov * Math.PI) / 360));
    }

    /** Before the frame: the scene camera's uniforms, the splats, the filter passes. */
    render(renderer: WebGPURenderer, camera: Camera): void {
        const size = renderer.getDrawingBufferSize(new Vector2());
        const w = Math.max(1, Math.floor(size.x)), h = Math.max(1, Math.floor(size.y));
        if (this.depthRT.width !== w || this.depthRT.height !== h) {
            this.depthRT.setSize(w, h); this.tmpRT.setSize(w, h); this.smoothRT.setSize(w, h);
            this.thickRT.setSize(Math.ceil(w / 2), Math.ceil(h / 2));
            this.u.texel.value.set(1 / w, 1 / h);
        }
        this.syncCamera(camera as PerspectiveCamera, h);
        this.sun.sync();
        const prevTarget = renderer.getRenderTarget();
        const prevColor = renderer.getClearColor(new Color());
        const prevAlpha = renderer.getClearAlpha();
        const prevAuto = renderer.autoClear;
        renderer.autoClear = true;
        renderer.setClearColor(new Color(0, 0, 0), 0);
        renderer.setRenderTarget(this.depthRT);
        renderer.render(this.depthScene, camera);
        renderer.setRenderTarget(this.thickRT);
        renderer.render(this.thickScene, camera);
        const [fromDepth, fromTmp, fromSmooth] = this.filters;
        const pass = (q: QuadMesh, dx: number, dy: number, to: RenderTarget) => {
            this.u.dir.value.set(dx, dy);
            renderer.setRenderTarget(to);
            q.render(renderer);
        };
        pass(fromDepth, 1, 0, this.tmpRT);
        pass(fromTmp, 0, 1, this.smoothRT);
        pass(fromSmooth, 1, 0, this.tmpRT);
        pass(fromTmp, 0, 1, this.smoothRT);
        renderer.setRenderTarget(prevTarget);
        renderer.setClearColor(prevColor, prevAlpha);
        renderer.autoClear = prevAuto;
    }

    dispose(): void {
        for (const rt of [this.depthRT, this.tmpRT, this.smoothRT, this.thickRT]) rt.dispose();
        for (const m of this.materials) m.dispose();
        this.sun.dispose();
        if (fluidComposite.surface === this) fluidComposite.surface = null;
    }
}
