// The only module that touches takram (atmosphere and geospatial). Its imports are dynamic (inside
// loadAtmosphere) so a broken takram build (e.g. the #111 patch missing after an upgrade) can only
// ever stop the 3D viewer (its card shows the error); the sidebar imports this file statically on every
// route for the loader and the error store. The local frame (frame.ts, geospatial) comes through here too.

import { writable } from 'svelte/store';
import { Matrix4, Vector3, type Camera, type DirectionalLight, type Object3D, type Texture } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import type { CloudsSettings } from './clouds/layers';

/** The takram clouds (clouds/cloudsRenderer.ts), created on demand by the sky (AtmosphereSky.svelte). */
export interface CloudsHandle {
    setSettings(s: CloudsSettings): void;
    update(renderer: WebGPURenderer, camera: Camera, sunDirWorld: Vector3, dt: number): void;
    /** Opaque geometry the clouds stop at (the terrain), or null. */
    setOccluder(o: Object3D | null): void;
    /** Sky switched away: stop drawing; the session keeps the clouds for the next mount. */
    deactivate(): void;
    /** The environment with the clouds (sky + clouds, PMREM) for scene.environmentNode. */
    readonly environmentNode: unknown;
    /** Its current cube texture, the previous one and the fade between them (0 → 1 after each refresh):
     *  the underwater view crossfades the sky it shows through the surface. */
    readonly environmentTexture: Texture;
    readonly environmentPrevious: Texture;
    readonly environmentFade: number;
    dispose(): void;
}

export interface AtmosphereRuntime {
    install(r: WebGPURenderer): void;
    /** frame.ts, loaded with takram: world (x = E, y = U, z = −N) → ECEF at the location. */
    worldToECEF(latDeg: number, lonDeg: number, altM: number): Matrix4;
    /** A water-plane point's geodetic position (degrees) through a frame (the map anchor's land check). */
    worldToGeodetic(frame: Matrix4, p: { x: number; z: number }): { latDeg: number; lonDeg: number };
    worldDirToECEF(m: Matrix4, dir: Vector3, out?: Vector3): Vector3;
    setFrame(m: Matrix4): void;
    setCamera(c: Camera): void;
    setSun(dirECEF: Vector3): void;
    setMoon(dirECEF: Vector3 | null): void;
    skyEnvironment(): unknown;
    aerialPerspective(color: unknown, depth: unknown, shadowLength?: unknown): unknown;
    /** TSL: takram's direct (sun) and indirect (sky) illuminance at a world point (spray droplets), and the
     *  moon's direct illuminance there with its world direction. */
    illuminanceAt(pointWorld: unknown): { direct: unknown; indirect: unknown; moon: unknown; moonDir: unknown };
    /** TSL: takram's scattering between two world points (the terrain mirrored in the water). */
    luminanceTransfer(fromWorld: unknown, toWorld: unknown): { transmittance: unknown; luminance: unknown };
    createLight(distance: number, body?: 'sun' | 'moon'): DirectionalLight & { indirect: { value: boolean } };
    /** The session's clouds: textures loaded and renderer built once (a failed load is retried). */
    createClouds(assetBase: string): Promise<CloudsHandle>;
    /** Clouds + haze over the aerial-perspective colour, or null without active clouds. */
    cloudsComposite(color: unknown, sceneDepth: Texture): unknown | null;
    /** The resolved light-shaft shadow length, or null without active clouds. */
    cloudsShadowLength(): unknown | null;
    /** Failing clouds: dispose them after this frame (the next createClouds builds them again) and
     *  tell the listeners — the Atmosphere sky owns what depends on them (environment, stores). */
    dropClouds(): void;
    onCloudsDropped(listener: () => void): () => void;
    /** The viewer unmounted: dispose the clouds and the atmosphere context (LUTs). */
    dispose(): void;
}

/** Why the runtime could not load (the viewer's card says it), null otherwise. */
export const atmosphereError = writable<string | null>(null);

export async function loadAtmosphere(): Promise<AtmosphereRuntime | null> {
    try {
        const [w, { context, transpose, vec2, vec4 }, f, { MOON_ILLUMINANCE_SCALE }] = await Promise.all([
            import('@takram/three-atmosphere/webgpu'),
            import('three/tsl'),
            import('./frame'),
            import('$lib/sim/effects/fluid/sprayOptics'),
        ]);
        const ctx = new w.AtmosphereContext();
        const frame = new Matrix4();
        const DOWN = new Vector3(0, -1, 0);
        let clouds: Promise<import('./clouds/cloudsRenderer').CloudsRenderer> | null = null;
        let cloudsReady: import('./clouds/cloudsRenderer').CloudsRenderer | null = null;
        const dropListeners = new Set<() => void>();
        const runtime: AtmosphereRuntime = {
            worldToECEF: f.worldToECEF,
            worldToGeodetic: f.worldToGeodetic,
            worldDirToECEF: f.worldDirToECEF,
            install(r) {
                // Casts: takram's typings target three 0.184.
                r.contextNode = context({ ...(r.contextNode.value as object), getAtmosphere: () => ctx });
                r.library.addLight(w.AtmosphereLightNode as never, w.AtmosphereLight);
            },
            setFrame(m) {
                frame.copy(m);
                ctx.matrixWorldToECEF.value.copy(m);
            },
            setCamera(c) {
                ctx.camera = c;
            },
            setSun(d) {
                ctx.sunDirectionECEF.value.copy(d);
            },
            setMoon(d) {
                // No moon (manual sun): point it straight down through the local frame.
                if (d) ctx.moonDirectionECEF.value.copy(d);
                else f.worldDirToECEF(frame, DOWN, ctx.moonDirectionECEF.value);
            },
            skyEnvironment: () => w.skyEnvironment(),
            aerialPerspective: (color, depth, shadowLength) => {
                const ap = w.aerialPerspective(color as never, depth as never, null, (shadowLength ?? null) as never);
                // No stars: takram's StarsNode draws a full-screen star texture every frame once it is in
                // the sky's graph.
                if (ap.skyNode) (ap.skyNode as never as { showStars: boolean }).showStars = false;
                return ap;
            },
            illuminanceAt: (pointWorld) => {
                /* eslint-disable @typescript-eslint/no-explicit-any */
                const c = ctx as never as { matrixWorldToECEF: any; altitudeCorrectionECEF: any; sunDirectionECEF: any; moonDirectionECEF: any; parametersNode: { worldToUnit: any } };
                const p = c.matrixWorldToECEF.mul(vec4(pointWorld as never, 1)).xyz.add(c.altitudeCorrectionECEF).mul(c.parametersNode.worldToUnit);
                const l = (w.getSplitScalarIlluminance as any)(p, c.sunDirectionECEF).toConst();
                // The moon as takram's moon light: the sun's direct illuminance along its direction, scaled
                // (0 below the horizon; pointed straight down without a moon).
                const m = (w.getSplitScalarIlluminance as any)(p, c.moonDirectionECEF).toConst();
                const moonDir = (transpose(c.matrixWorldToECEF) as any).mul(vec4(c.moonDirectionECEF, 0)).xyz.normalize();   // Rᵀ·d (the frame is orthonormal)
                /* eslint-enable @typescript-eslint/no-explicit-any */
                return { direct: l.get('direct'), indirect: l.get('indirect'), moon: m.get('direct').mul(MOON_ILLUMINANCE_SCALE), moonDir };
            },
            luminanceTransfer: (fromWorld, toWorld) => {
                // Casts: TSL nodes built from this context (as the clouds' march does).
                /* eslint-disable @typescript-eslint/no-explicit-any */
                const c = ctx as never as { matrixWorldToECEF: any; altitudeCorrectionECEF: any; sunDirectionECEF: any; parametersNode: { worldToUnit: any } };
                const toUnit = (p: unknown) => c.matrixWorldToECEF.mul(vec4(p as never, 1)).xyz.add(c.altitudeCorrectionECEF).mul(c.parametersNode.worldToUnit);
                const t = (w.getIndirectLuminanceToPoint as any)(toUnit(fromWorld), toUnit(toWorld), vec2(0), c.sunDirectionECEF).toConst();
                /* eslint-enable @typescript-eslint/no-explicit-any */
                return { transmittance: t.get('transmittance'), luminance: t.get('luminance') };
            },
            createLight: (distance, body = 'sun') => new w.AtmosphereLight(distance, body) as never,
            createClouds: (assetBase) => {
                clouds ??= Promise.all([import('./clouds/assets'), import('./clouds/cloudsRenderer')])
                    .then(async ([{ loadCloudTextures }, { CloudsRenderer }]) => new CloudsRenderer(ctx, await loadCloudTextures(assetBase)))
                    .then((r) => (cloudsReady = r))
                    .catch((e) => {
                        clouds = null;
                        throw e;
                    });
                return clouds;
            },
            cloudsComposite: (color, sceneDepth) => (cloudsReady?.active ? cloudsReady.composite(color, sceneDepth) : null),
            cloudsShadowLength: () => (cloudsReady?.active ? cloudsReady.shadowLength() : null),
            dropClouds: () => {
                // Disposed after this frame: the render stage may still sample its targets.
                const r = cloudsReady;
                if (r) setTimeout(() => r.dispose(), 0);
                cloudsReady = null;
                clouds = null;
                for (const l of [...dropListeners]) l();
            },
            onCloudsDropped: (listener) => {
                dropListeners.add(listener);
                return () => dropListeners.delete(listener);
            },
            dispose: () => {
                cloudsReady?.dispose();
                cloudsReady = null;
                clouds = null;
                ctx.dispose();
            },
        };
        return runtime;
    } catch (e) {
        console.error('[atmosphere] takram WebGPU runtime unavailable — no sky', e);
        atmosphereError.set(e instanceof Error ? e.message : String(e));
        return null;
    }
}
