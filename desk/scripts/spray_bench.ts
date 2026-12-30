// The bench of the desk's spray (spray_bench.py runs it): the solver of the page with struts that run at
// one speed and with given frame times; each particle is read back. A sheet that is stable has the
// sideways speed and the width of a free flight (`edit: 'ball'`).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector3 } from 'three';
import { FluidSim, SIDE_FLOATS, sheetLayers } from '$lib/sim/effects/fluid/fluid';
import { DEFAULTS } from '$lib/sim/effects/fluid/p4a/sim';
import { gridHeights } from '$lib/waves/surface';
import { EmissionHistory, INLINE_LAUNCH, spawnGrid } from '$lib/sim/effects/sheet';
type Dt = (i: number) => number;
const pat: Record<string, Dt> = {
  d144: () => 1 / 144, d60: () => 1 / 60, d30: () => 1 / 30, 
  jit: (i) => (i % 2 ? 0.002 : 0.031), tiny: (i) => (i % 10 === 9 ? 0.0004 : 1 / 60), rnd: (i) => 0.004 + 0.026 * (((i * 7919) % 101) / 101),
};
const edits: Record<string, (c: string) => string> = { base: (c) => c,
  ball: (c) => c.replace('d = d * P.d.y * P.shift.w;', 'd = d * P.shift.w * 0.0;').replace('P.c.z * visc + P.a.x * acc', '0.0 * visc + 0.0 * acc'), };
let adapter: any;
async function run(o: any) {
  const { U = 6.4, dt = 'd60', edit = 'base', seconds = 1.6, struts = 1, boost = 1, chord = 0.15, count = 16384, d = undefined as number | undefined, opt = {} } = o;
  adapter = await (navigator as any).gpu.requestAdapter();
  const l = adapter.limits, device = await adapter.requestDevice({ requiredFeatures: ['timestamp-query'], requiredLimits: { maxStorageBuffersPerShaderStage: Math.min(10, l.maxStorageBuffersPerShaderStage) } });
  const errs: string[] = []; device.addEventListener('uncapturederror', (e: any) => errs.push(e.error.message));
  const mk = device.createShaderModule.bind(device);
  device.createShaderModule = (d: any) => mk({ ...d, code: edits[edit](d.code) });
  const renderer: any = { backend: { device, compatibilityMode: false, get: (v: any) => (v === gridHeights.value ? { buffer: sea } : undefined) } };
  const sea = device.createBuffer({ size: 4 * gridHeights.value.count, usage: 0x88 });   // calm
  const sim = new FluidSim(count, d), hist = Array.from({ length: struts }, () => new EmissionHistory());
  const grids = new Float32Array(8 * 2 * SIDE_FLOATS), live = new Array(8).fill(false);
  let t = 0, x = 0; const P = (globalThis as any).DEF ??= { ...DEFAULTS }; Object.assign(DEFAULTS, P, opt); const out: any[] = [], ems: any[] = [];
  for (let k = 0; k < struts; k++) ems.push({ flowSpeed: U, rate: 1, velocity: { x: U, y: 0, z: 0 } });
  for (let i = 0; i < 40; i++) { const s = t - (40 - i) / 60; hist.forEach((h, k) => h.push(state(U, U * s, k, chord, s))); }
  const st = Math.round(seconds / avg(pat[dt])), next = Math.max(1, Math.round(st / 40));
  for (let i = 0; i < st; i++) {
    const h = pat[dt](i); t += h; x = U * t;
    hist.forEach((H, k) => { H.push(state(U, x, k, chord, t)); live[k] = spawnGrid(H, t, 1, boost, grids, 2 * k * SIDE_FLOATS, INLINE_LAUNCH); });
    sim.step(renderer, new Vector3(x, 0, 0), grids, live, ems, h, sheetLayers(boost), 1);
    await device.queue.onSubmittedWorkDone(); await new Promise((r) => setTimeout(r, 0));
    if (t > 0.6 && i % next === 0) out.push(await stats(device, (sim as any).sim, (sim as any).anchor.x, x, U));
  }
  const m = (k: string) => { const v = out.map((r) => r[k]).sort((a, b) => a - b); return [v[v.length >> 1], v[v.length - 1]].map((q) => +q.toFixed(3)); };
  const res: any = { ...o, sub: sim.lastSubsteps, errs: errs.slice(0, 1) };
  for (const k of ['live', 'vzRms', 'vzP99', 'vzMax', 'zRms', 'yMax', 'vyMax', 'rhoP99', 'fast']) res[k] = m(k);
  const pr = sim.profile(); if (pr) { delete pr.frames; res.ms = +Object.values(pr).reduce((a, b) => a + b, 0).toFixed(3); }
  sim.dispose(); device.destroy(); return res;
}
const avg = (f: Dt) => { let s = 0; for (let i = 0; i < 100; i++) s += f(i); return s / 100; };
function state(U: number, x: number, k: number, chord: number, time: number): any {
  return { time, point: new Vector3(x - (k >> 1) * 1.5, 0, (k % 2) * 1.2), velocity: new Vector3(U, 0, 0), chordDir: new Vector3(-1, 0, 0), up: new Vector3(0, 1, 0), sideDir: new Vector3(0, 0, 1), flowSpeed: U, chord, thickness: 0.12 * chord };
}
async function stats(dev: any, s: any, ax: number, x: number, U: number) {
  const n = s.cap, B = s.buf, p = s.parity === 0 ? 'A' : 'B', r = dev.createBuffer({ size: n * 36, usage: 9 });
  const e = dev.createCommandEncoder(); e.copyBufferToBuffer(B['pos' + p], 0, r, 0, n * 16); e.copyBufferToBuffer(B['vel' + p], 0, r, n * 16, n * 16); e.copyBufferToBuffer(B.density, 0, r, n * 32, n * 4); dev.queue.submit([e.finish()]);
  await r.mapAsync(1); const f = new Float32Array(r.getMappedRange().slice(0)); r.unmap(); r.destroy();
  const vz: number[] = [], rho: number[] = []; let z2 = 0, yM = 0, vyM = 0, live = 0, fast = 0;
  for (let i = 0; i < n; i++) { if (f[4 * i + 3] < 0.5) continue; live++;
    const o = 4 * n + 4 * i, z = f[4 * i + 2]; vz.push(Math.abs(f[o + 2])); rho.push(f[8 * n + i] / 1000);
    const zc = z - Math.round(z / 1.2) * 1.2; z2 += zc * zc; yM = Math.max(yM, f[4 * i + 1]); vyM = Math.max(vyM, f[o + 1]); if (Math.abs(f[o + 2]) > 0.5) fast++; }
  const v2 = vz.reduce((a, b) => a + b * b, 0); vz.sort((a, b) => a - b); rho.sort((a, b) => a - b);
  const q = (v: number[], a: number) => v[Math.min(v.length - 1, Math.floor(a * v.length))] ?? 0;
  return { live, vzRms: Math.sqrt(v2 / Math.max(1, live)), vzP99: q(vz, 0.99), vzMax: q(vz, 1), zRms: Math.sqrt(z2 / Math.max(1, live)), yMax: yM, vyMax: vyM, rhoP99: q(rho, 0.99), fast };
}
(globalThis as any).bench = run; (globalThis as any).ready = true;
