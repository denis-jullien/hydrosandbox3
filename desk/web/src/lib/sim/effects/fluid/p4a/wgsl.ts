// Adapted from Particles4All (https://github.com/matsuoka-601/Particles4All), src/wgsl.js —
// Copyright (c) 2026 matsuoka-601, MIT License (see LICENSE-Particles4All next to this file).
// Changes: the closed box's dense grid → a hashed cell table (open air around a moving boat, dead
// particles sorted into a last bucket), no boundary particles / rigid bodies, the box clamp → our
// hull height map, death on landing, an emitter writing into the free (dead) tail, the anisotropic
// kernels for the renderer, anchor shifts. Positions are relative to an anchor near the boat
// (float32 far from the world origin).

import { DIRECT_AT, WAVE_FULL_RADIUS } from '$lib/waves/surface';

const WAVE_FN_SRC = /* wgsl */ `
// surface.ts waveSurface (η only): the sea's grid and the water's fade around the vessel; at an
// anchor-relative point.
fn waterHeight(pRel: vec3f) -> f32 {
  let wx = pRel.x + P.wave1.z; let wz = pRel.z + P.wave1.w;
  let xN = -(wz - P.wave1.y); let yE = wx - P.wave1.x;
  let reach = distance(vec2f(wx, wz), P.wave1.xy);
  if (reach >= P.wave0.y) { return 0.0; }
  var h = 0.0;
  let side = u32(P.wave2.x);
  if (side > 0u) {
    // The cubic B-spline of the grid's nodes.
    let c = (vec2f(yE, -xN) - P.wave2.zw) / P.wave2.y;
    let c0 = floor(c); let t = c - c0; let s = 1.0 - t;
    let wx4 = vec4f(s.x * s.x * s.x, t.x * t.x * (3.0 * t.x - 6.0) + 4.0, s.x * s.x * (3.0 * s.x - 6.0) + 4.0, t.x * t.x * t.x) / 6.0;
    let wz4 = vec4f(s.y * s.y * s.y, t.y * t.y * (3.0 * t.y - 6.0) + 4.0, s.y * s.y * (3.0 * s.y - 6.0) + 4.0, t.y * t.y * t.y) / 6.0;
    let corner = (u32(c0.y) - 1u) * side + u32(c0.x) - 1u;
    for (var j = 0u; j < 4u; j++) {
      let o = corner + j * side;
      h += wz4[j] * dot(wx4, vec4f(sea[o], sea[o + 1u], sea[o + 2u], sea[o + 3u]));
    }
  }
  // The components that are not on the grid, each (a, kN, kE, the phase at the vessel).
  let n = u32(P.wave0.w);
  for (var i = 0u; i < n; i++) {
    let o = ${DIRECT_AT}u + 4u * i;
    h += sea[o] * cos(sea[o + 1u] * xN + sea[o + 2u] * yE + sea[o + 3u]);
  }
  let fade = clamp((P.wave0.y - reach) / (P.wave0.y - ${WAVE_FULL_RADIUS.toFixed(1)}), 0.0, 1.0);
  return h * fade;
}
`;

export const prelude = /* wgsl */ `
struct Params {
  a : vec4f,     // dt, h, h2, poly6
  b : vec4f,     // spikyGrad, gravity, mass, rho0
  c : vec4f,     // invRho0, cfmEps, xsphC, omega
  d : vec4f,     // invDt, volume, tension, cohes
  e : vec4f,     // cohesTerm, landing mass (kg: sim.ts landingMass), maxAge, frameDt
  f : vec4u,     // cap, nCells, nEmit, tick
  g : vec4f,     // sCorrK, sCorrWq, spacing, hullOn
  hullMap : vec4f,   // x0, z0, cell, cells per side
  toBoat : mat4x4f,
  toWorld : mat4x4f,
  shift : vec4f,     // xyz: anchor shift, w: the share of the density correction (sim.ts correctionShare)
  extra : vec4f,     // y: emitters in the table, z: last frame's table size (the live count's slot)
  wave0 : vec4f,     // 0, fadeRadius, height bound (sea.ts heightBound), components not on the grid
  wave1 : vec4f,     // vessel x, z (fade centre), anchor x, z
  wave2 : vec4f,     // the sea's grid: side (0: none), cell, node (0, 0) from the vessel x, z
  wake0 : vec4f,     // wake grid: dx, N, on, bubbles per landing (× 10⁶)
  wake1 : vec4f,     // ripple per landing (× 10⁶)
  wakeB0 : vec4f,    // spectral wake broad band: origin − anchor x, z, dx, N (0: none)
  wakeB1 : vec4f,    // spectral wake strut band, likewise
}
@group(0) @binding(0) var<uniform> P : Params;

fn cellOf(p: vec3f) -> vec3i { return vec3i(floor(p / P.a.y)); }
fn hashCell(c: vec3i) -> u32 {
  return ((u32(c.x) * 73856093u) ^ (u32(c.y) * 19349663u) ^ (u32(c.z) * 83492791u)) % P.f.y;
}
/** Sort key: live particles by their cell's bucket, dead ones last. */
fn keyOf(p: vec4f) -> u32 { return select(P.f.y, hashCell(cellOf(p.xyz)), p.w > 0.5); }
fn poly6(r2: f32) -> f32 {
  let t = P.a.z - r2;
  return select(0.0, P.a.w * t * t * t, r2 < P.a.z);
}
`;

/** The cells around `centre` that a sphere of `reach` cells touches: BODY runs with j for each particle of
 *  their buckets, then the cell `c` (two cells can share a bucket: a particle counts in its own cell). */
const cells = (centre: string, reach: number, body: string) => /* wgsl */ `
  let cc0 = cellOf(${centre});
  let inCell = ${centre} / P.a.y - vec3f(cc0);          // 0 to 1
  for (var dz = -${reach}; dz <= ${reach}; dz++) {
    let gz = max(0.0, max(f32(dz) - inCell.z, inCell.z - f32(dz) - 1.0));
    for (var dy = -${reach}; dy <= ${reach}; dy++) {
      let gy = max(0.0, max(f32(dy) - inCell.y, inCell.y - f32(dy) - 1.0));
      for (var dx = -${reach}; dx <= ${reach}; dx++) {
        let gx = max(0.0, max(f32(dx) - inCell.x, inCell.x - f32(dx) - 1.0));
        if (gx * gx + gy * gy + gz * gz >= ${(reach * reach).toFixed(1)}) { continue; }
        let c = cc0 + vec3i(dx, dy, dz);
        let k = hashCell(c);
        let e = cellStart[k + 1u];
        for (var j = cellStart[k]; j < e; j++) {
          ${body}
        }
      }
    }
  }
`;

/** The neighbours of point pi: BODY runs with j, rij, r2 (live j ≠ i within h). */
const neighbours = (body: string) => cells('pi', 1, /* wgsl */ `
          if (j == i) { continue; }
          let pj = pred[j];
          let rij = pi - pj.xyz;
          let r2 = dot(rij, rij);
          if (r2 >= P.a.z || pj.w < 0.5 || any(cellOf(pj.xyz) != c)) { continue; }
          ${body}`);

const head = /* wgsl */ `
@compute @workgroup_size(256)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= P.f.x) { return; }
`;

export const predictWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read_write> pos  : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> vel  : array<vec4f>;
@group(0) @binding(3) var<storage, read_write> pred : array<vec4f>;
${head}
  if (pos[i].w < 0.5) { pred[i] = pos[i]; return; }
  let v = vel[i].xyz + P.a.x * vec3f(0.0, -P.b.y, 0.0);
  vel[i] = vec4f(v, vel[i].w);
  // Not shed yet at the end of this substep (a negative age: emitWGSL): it flies alone to the trailing
  // edge, in no cell, so nothing meets it before it leaves the strut.
  pred[i] = vec4f(pos[i].xyz + P.a.x * v, select(0.0, 1.0, vel[i].w + P.a.x >= 0.0));
}
`;

export const countWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pred      : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> cellCount : array<atomic<u32>>;
${head}
  atomicAdd(&cellCount[keyOf(pred[i])], 1u);
}
`;

// Exclusive scan over nCells + 1 buckets (the dead bucket last): per-block in shared memory, a
// serial pass over the block sums, then the block offsets added.
export const scanBlockWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       cellCount : array<u32>;
@group(0) @binding(2) var<storage, read_write> cellStart : array<u32>;
@group(0) @binding(3) var<storage, read_write> blockSum  : array<u32>;
var<workgroup> tmp : array<u32, 256>;
@compute @workgroup_size(256)
fn main(@builtin(global_invocation_id) gid: vec3u, @builtin(local_invocation_id) lid: vec3u,
        @builtin(workgroup_id) wid: vec3u) {
  let n = P.f.y + 1u;
  let i = gid.x;
  let t = lid.x;
  tmp[t] = select(0u, cellCount[i], i < n);
  workgroupBarrier();
  for (var off = 1u; off < 256u; off = off << 1u) {
    var v = tmp[t];
    if (t >= off) { v = v + tmp[t - off]; }
    workgroupBarrier();
    tmp[t] = v;
    workgroupBarrier();
  }
  if (i < n) { cellStart[i] = select(tmp[t - 1u], 0u, t == 0u); }
  if (t == 255u) { blockSum[wid.x] = tmp[255]; }
}
`;

export const scanBlocksWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read_write> blockSum : array<u32>;
@compute @workgroup_size(1)
fn main() {
  let nBlocks = (P.f.y + 1u + 255u) / 256u;
  var run = 0u;
  for (var b = 0u; b < nBlocks; b++) {
    let v = blockSum[b];
    blockSum[b] = run;
    run = run + v;
  }
  blockSum[nBlocks] = run;
}
`;

export const scanAddWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read_write> cellStart : array<u32>;
@group(0) @binding(2) var<storage, read>       blockSum  : array<u32>;
@compute @workgroup_size(256)
fn main(@builtin(global_invocation_id) gid: vec3u, @builtin(workgroup_id) wid: vec3u) {
  let n = P.f.y + 1u;
  let i = gid.x;
  if (i > n) { return; }
  if (i == n) { cellStart[i] = blockSum[(n + 255u) / 256u]; return; }
  cellStart[i] = cellStart[i] + blockSum[wid.x];
}
`;

export const scatterSlotWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pred      : array<vec4f>;
@group(0) @binding(2) var<storage, read>       cellStart : array<u32>;
@group(0) @binding(3) var<storage, read_write> cursor    : array<atomic<u32>>;
@group(0) @binding(4) var<storage, read_write> slot      : array<u32>;
${head}
  let k = keyOf(pred[i]);
  slot[i] = cellStart[k] + atomicAdd(&cursor[k], 1u);
}
`;

export const scatterMoveWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       slot  : array<u32>;
@group(0) @binding(2) var<storage, read>       pos   : array<vec4f>;
@group(0) @binding(3) var<storage, read>       vel   : array<vec4f>;
@group(0) @binding(4) var<storage, read>       pred  : array<vec4f>;
@group(0) @binding(5) var<storage, read_write> pos2  : array<vec4f>;
@group(0) @binding(6) var<storage, read_write> vel2  : array<vec4f>;
@group(0) @binding(7) var<storage, read_write> pred2 : array<vec4f>;
${head}
  let s = slot[i];
  pos2[s] = pos[i];
  vel2[s] = vel[i];
  pred2[s] = pred[i];
}
`;

export const lambdaWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pred      : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> lambda    : array<f32>;
@group(0) @binding(3) var<storage, read_write> density   : array<f32>;
@group(0) @binding(4) var<storage, read>       cellStart : array<u32>;
@group(0) @binding(5) var<storage, read_write> normalBuf : array<vec4f>;
${head}
  if (pred[i].w < 0.5) { lambda[i] = 0.0; density[i] = P.b.w; normalBuf[i] = vec4f(0.0); return; }
  let pi = pred[i].xyz;
  var rho = P.b.z * poly6(0.0);
  var gradSum = vec3f(0.0);
  var sumGrad2 = 0.0;
  ${neighbours(`
          rho += P.b.z * poly6(r2);
          if (r2 > 1.0e-12) {
            let r = sqrt(r2);
            let hr = P.a.y - r;
            let g = (P.d.y * P.b.x * hr * hr / r) * rij;
            gradSum += g;
            sumGrad2 += dot(g, g);
          }`)}
  density[i] = rho;
  // The Akinci normal h·Σ (m/ρ)·∇W from the sum the constraint has already (its volumes at ρ0; here at
  // this particle's density): no neighbour loop of its own.
  normalBuf[i] = vec4f(gradSum * (P.a.y * P.b.w / max(rho, 0.5 * P.b.w)), 0.0);
  let C = rho * P.c.x - 1.0;
  lambda[i] = select(0.0, -C / (dot(gradSum, gradSum) + sumGrad2 + P.c.y + 1.0e-12), C > 0.0);
}
`;

// The hull (2.5D height map in the boat frame: bottom, top per cell): a point inside leaves through
// the face it is nearer, or the bottom when it came from below (hullMap.ts).
const hullPush = /* wgsl */ `
fn hullPush(p: vec3f, prev: vec3f) -> vec4f {
  if (P.g.w < 0.5) { return vec4f(p, 1.0); }
  let lp = (P.toBoat * vec4f(p, 1.0)).xyz;
  let n = i32(P.hullMap.w);
  let cx = i32(floor((lp.x - P.hullMap.x) / P.hullMap.z));
  let cz = i32(floor((lp.z - P.hullMap.y) / P.hullMap.z));
  if (cx < 0 || cz < 0 || cx >= n || cz >= n) { return vec4f(p, 1.0); }
  let bt = hull[cz * n + cx];
  if (!(lp.y > bt.x && lp.y < bt.y)) { return vec4f(p, 1.0); }
  let wasBelow = (P.toBoat * vec4f(prev, 1.0)).y <= bt.x;
  let y = select(bt.y + 0.002, bt.x - 0.002, wasBelow || (lp.y - bt.x <= bt.y - lp.y));
  // A deep push (a thin hull part, the hull moving over the particle) would launch it (v = Δx/dt):
  // the water is absorbed instead.
  // Deeper than its own way in this substep, that is.
  let deep = abs(y - lp.y) > max(2.0 * P.g.z, distance(p, prev));
  return vec4f((P.toWorld * vec4f(lp.x, y, lp.z, 1.0)).xyz, select(1.0, 0.0, deep));
}
`;

export const deltaWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pred      : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> predOut   : array<vec4f>;
@group(0) @binding(3) var<storage, read>       lambda    : array<f32>;
@group(0) @binding(4) var<storage, read>       cellStart : array<u32>;
@group(0) @binding(5) var<storage, read>       pos       : array<vec4f>;
@group(0) @binding(6) var<storage, read>       hull      : array<vec2f>;
@group(0) @binding(7) var<storage, read_write> push      : array<vec4f>;
${hullPush}
${head}
  if (pred[i].w < 0.5) { predOut[i] = pred[i]; return; }
  let pi = pred[i].xyz;
  let li = lambda[i];
  var d = vec3f(0.0);
  ${neighbours(`
          if (r2 < 1.0e-12) { continue; }
          let r = sqrt(r2);
          let hr = P.a.y - r;
          let s = P.b.x * hr * hr / r;
          let t = P.a.z - r2;
          let ratio = P.a.w * t * t * t * P.g.y;
          let r2r = ratio * ratio;
          let sc = -P.g.x * r2r * r2r;
          d += (li + lambda[j] + sc) * s * rij;`)}
  d = d * P.d.y * P.shift.w;
  // Corrections capped at half the spacing (bursts).
  d = d / max(1.0, length(d) / (0.5 * P.g.z));
  let moved = pi + d * P.c.w;
  let hp = hullPush(moved, pos[i].xyz);
  // The hull's push is not motion (v = Δx/dt would fling the water): recorded, removed in velFromPos.
  push[i] = vec4f(push[i].xyz + hp.xyz - moved, 0.0);
  predOut[i] = hp;
}
`;

export const velFromPosWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pos  : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> vel  : array<vec4f>;
@group(0) @binding(3) var<storage, read>       pred : array<vec4f>;
@group(0) @binding(4) var<storage, read_write> push : array<vec4f>;
${head}
  let pu = push[i].xyz;
  push[i] = vec4f(0.0);
  if (pos[i].w < 0.5) { return; }
  // Velocity from the solver's displacement minus the hull's push; against the hull (pushed), the
  // velocity into it is removed — the water slides along the hull (FleX-style contact).
  var v = (pred[i].xyz - pos[i].xyz - pu) * P.d.x;
  let pl = length(pu);
  if (pl > 1.0e-7) {
    let n = pu / pl;
    let vn = dot(v, n);
    if (vn < 0.0) { v = v - n * vn; }
  }
  vel[i] = vec4f(v, vel[i].w);
}
`;

// XSPH, and Akinci et al. 2013's surface tension — cohesion spline + curvature (normal difference),
// K_ij = 2ρ0 / (ρi + ρj) — in one neighbour loop, each substep: the tension's impulse over a whole frame
// (once a frame, tried before) is past its stability limit, and the sheet oscillated and broke up.
export const xsphTensionWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pred      : array<vec4f>;
@group(0) @binding(2) var<storage, read>       vel       : array<vec4f>;
@group(0) @binding(3) var<storage, read>       density   : array<f32>;
@group(0) @binding(4) var<storage, read_write> corr      : array<vec4f>;
@group(0) @binding(5) var<storage, read>       normalBuf : array<vec4f>;
@group(0) @binding(6) var<storage, read>       cellStart : array<u32>;
${head}
  corr[i] = vec4f(0.0);
  if (pred[i].w < 0.5) { return; }
  let pi = pred[i].xyz;
  let vi = vel[i].xyz;
  let ni = normalBuf[i].xyz;
  let rhoi = density[i];
  var visc = vec3f(0.0);
  var acc = vec3f(0.0);
  ${neighbours(`
          let rhoj = density[j];
          visc += (P.b.z * poly6(r2) / max(rhoj, 0.5 * P.b.w)) * (vel[j].xyz - vi);
          if (r2 >= 1.0e-12) {
            let r = sqrt(r2);
            let hrr = P.a.y - r;
            let k = hrr * hrr * hrr * r * r * r;
            var cw = P.d.w * (2.0 * k - P.e.x);
            if (2.0 * r > P.a.y) { cw = P.d.w * k; }
            let fCoh = (-P.d.z * P.b.z * cw / r) * rij;
            let fCurv = -P.d.z * (ni - normalBuf[j].xyz);
            acc += (2.0 * P.b.w / (rhoi + rhoj)) * (fCoh + fCurv);
          }`)}
  corr[i] = vec4f(P.c.z * visc + P.a.x * acc, 0.0);
}
`;

// Velocity update, then death: below the water, too old or far away.
export const finalizeWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read_write> pos  : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> vel  : array<vec4f>;
@group(0) @binding(3) var<storage, read>       pred : array<vec4f>;
@group(0) @binding(4) var<storage, read>       corr : array<vec4f>;
@group(0) @binding(5) var<storage, read>       sea  : array<f32>;
@group(0) @binding(6) var<storage, read_write> bubbleDep : array<atomic<u32>>;
@group(0) @binding(7) var<storage, read_write> rippleDep : array<atomic<u32>>;
@group(0) @binding(8) var<storage, read>       wakeEtaBuf0 : array<f32>;
@group(0) @binding(9) var<storage, read>       wakeEtaBuf1 : array<f32>;
@group(0) @binding(10) var<storage, read_write> splashDep : array<atomic<u32>>;
${WAVE_FN_SRC}
// The spectral wake's η (a band's buffer, bilinear) at an anchor-relative point; 0 outside or absent.
fn wakeEtaB(slot: vec4f, pRel: vec3f) -> f32 {
  let n = slot.w;
  if (n < 1.0) { return 0.0; }
  let c = (pRel.xz - slot.xy) / slot.z;
  if (c.x < 0.0 || c.y < 0.0 || c.x > n - 2.0 || c.y > n - 2.0) { return 0.0; }
  let c0 = floor(c); let t = c - c0;
  let i = u32(c0.y) * u32(n) + u32(c0.x);
  return mix(mix(wakeEtaBuf0[i], wakeEtaBuf0[i + 1u], t.x), mix(wakeEtaBuf0[i + u32(n)], wakeEtaBuf0[i + u32(n) + 1u], t.x), t.y);
}
fn wakeEtaS(slot: vec4f, pRel: vec3f) -> f32 {
  let n = slot.w;
  if (n < 1.0) { return 0.0; }
  let c = (pRel.xz - slot.xy) / slot.z;
  if (c.x < 0.0 || c.y < 0.0 || c.x > n - 2.0 || c.y > n - 2.0) { return 0.0; }
  let c0 = floor(c); let t = c - c0;
  let i = u32(c0.y) * u32(n) + u32(c0.x);
  return mix(mix(wakeEtaBuf1[i], wakeEtaBuf1[i + 1u], t.x), mix(wakeEtaBuf1[i + u32(n)], wakeEtaBuf1[i + u32(n) + 1u], t.x), t.y);
}
${head}
  if (pos[i].w < 0.5) { return; }
  var v = vel[i].xyz + corr[i].xyz;
  v = v / max(1.0, length(v) / 15.0);
  let age = vel[i].w + P.a.x;
  let p = pred[i].xyz;
  // The sea only where it can reach (above the amplitude bound nothing has landed), evaluated once.
  var seaY = -1.0e9;
  if (p.y <= P.wave0.z) { seaY = waterHeight(p) + wakeEtaB(P.wakeB0, p) + wakeEtaS(P.wakeB1, p); }
  let landed = pred[i].w > 0.5 && p.y <= seaY;
  let alive = age < 0.0 || (pred[i].w > 0.5 && !landed && age < P.e.z && abs(p.x) < 60.0 && abs(p.z) < 60.0);
  vel[i] = vec4f(v, age);
  pos[i] = vec4f(p, select(0.0, 1.0, alive));
  // Landing momentum into the strut band (band-relative cells): the wave solver's splash impulse, over the
  // square of cells that the particle covers in its sheet (one cell for small particles).
  if (landed && P.wakeB1.w > 0.5) {
    let s = P.wakeB1;
    let side = max(1.0, floor(1.25 * P.g.z / s.z + 0.5));
    let c0 = floor((p.xz - s.xy) / s.z - 0.5 * (side - 1.0));
    let part = u32(P.e.y * abs(v.y) * 1.0e6 / (side * side));
    for (var q = 0u; q < u32(side * side); q++) {
      let cs = c0 + vec2f(f32(q % u32(side)), f32(q / u32(side)));
      if (cs.x >= 0.0 && cs.y >= 0.0 && cs.x < s.w && cs.y < s.w) {
        atomicAdd(&splashDep[u32(cs.y) * u32(s.w) + u32(cs.x)], part);
      }
    }
  }
  // Landing: bubbles and ripple intensity into the trail (trail/sources landingDeposits), at the toroidal
  // texel of its world cell.
  if (landed && P.wake0.z > 0.5) {
    let n = P.wake0.y;
    let xz = vec2f(p.x + P.wave1.z, p.z + P.wave1.w);
    let t = floor(fract(xz / (P.wake0.x * n)) * n);
    let idx = u32(t.y) * u32(n) + u32(t.x);
    atomicAdd(&bubbleDep[idx], u32(P.wake0.w));
    atomicAdd(&rippleDep[idx], u32(P.wake1.x));
  }
}
`;

// New particles into the free tail (dead particles sort last: cellStart[nCells] = live count), per
// emitter (the table: start, columns, rows, layers): the inline sheet's band (spawn row, SPAWN_K
// nodes: position, velocity; the side-1 slot 0 holds the strut velocity) as a regular lattice (Particles4All's hose: random placement
// makes close pairs that explode) — columns across the band × rows along the frame's path × layers
// along the sheet normal (intensity ×), each placed along its ballistic path over the frame.
export const emitWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read_write> pos       : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> vel       : array<vec4f>;
@group(0) @binding(3) var<storage, read>       cellStart : array<u32>;
@group(0) @binding(4) var<storage, read>       spawn     : array<vec4f>;
@group(0) @binding(5) var<storage, read>       emitters  : array<vec4u>;
fn hash1(x: u32) -> f32 {
  var h = x * 747796405u + 2891336453u;
  h = ((h >> ((h >> 28u) + 4u)) ^ h) * 277803737u;
  return f32((h >> 22u) ^ h) / 4294967295.0;
}
@compute @workgroup_size(256)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let k = gid.x;
  if (k >= P.f.z) { return; }
  let i = cellStart[u32(P.extra.z)] + k;   // the live count: the dead bucket's start, last frame's table
  if (i >= P.f.x) { return; }
  var e = 0u;
  let ne = u32(P.extra.y);
  for (var q = 1u; q < ne; q++) { if (k >= emitters[q].x) { e = q; } }
  let info = emitters[e];
  let ke = k - info.x;
  let cols = max(1u, info.y);
  let L = max(1u, info.w);
  let seed = k * 9781u + P.f.w * 6271u;
  // One inline sheet (the rooster tail): side + only.
  let side = 0u;
  let layer = ke % L;
  let m = ke / L;
  let col = m % cols;
  let row = m / cols;
  let K = SPAWN_K;
  let band = (f32(col) + 0.5 + (hash1(seed + 1u) - 0.5) * 0.3) / f32(cols) * f32(K - 1u);
  let k0 = min(u32(band), K - 2u);
  let t = band - f32(k0);
  let base = (e * 2u + side) * K * 2u;
  let p0 = mix(spawn[base + k0 * 2u].xyz, spawn[base + (k0 + 1u) * 2u].xyz, t);
  let v0 = mix(spawn[base + k0 * 2u + 1u].xyz, spawn[base + (k0 + 1u) * 2u + 1u].xyz, t);
  // The rows are one lattice across the frames, whatever their length: the newest left the edge a
  // fraction lead.x of a row ago, the frame's path is lead.y rows. Ages at the START of the frame
  // (negative: shed during it, predictWGSL): where the older particles still are, so the step moves both.
  let lead = spawn[(e * 2u + 1u) * K * 2u + 1u];
  let tau = max((f32(row) + lead.x + (hash1(seed + 2u) - 0.5) * 0.3) / lead.y - 1.0, -0.999) * P.e.w;
  let jitter = (vec3f(hash1(seed + 3u), hash1(seed + 4u), hash1(seed + 5u)) - 0.5) * 0.1 * P.g.z;
  let tangent = spawn[base + (k0 + 1u) * 2u].xyz - spawn[base + k0 * 2u].xyz;
  let nrm = normalize(cross(tangent, v0) + vec3f(1.0e-9));
  let off = nrm * ((f32(layer) - 0.5 * f32(L - 1u)) * 1.25 * P.g.z);
  // A small sideways spread (≈ ±3°) along the sheet normal: the sheet thickens as it flies.
  let spreadV = nrm * ((hash1(seed + 6u) - 0.5) * 0.1 * length(v0));
  // Laid out along the trailing edge's path: the strut moves on, so a particle of age τ sits at
  // the edge + (its velocity − the strut's)·τ (spawn side-1 slot 0 holds the strut velocity). The
  // spawn rows are the sheet A0 after the edge: back to the edge itself (no gap).
  let vStrut = spawn[(e * 2u + 1u) * K * 2u].xyz;
  let A0 = SPAWN_A0;
  let vEdge = v0 + vec3f(0.0, P.b.y * A0, 0.0);
  let pNow = p0 - (vEdge - vStrut) * A0 + vec3f(0.0, 0.5 * P.b.y * A0 * A0, 0.0);   // fluid.edgeFromRow
  let pEdge = pNow - vStrut * P.e.w;                       // the edge at the start of the frame
  pos[i] = vec4f(pEdge + (vEdge - vStrut) * tau + vec3f(0.0, -0.5 * P.b.y * tau * tau, 0.0) + jitter + off, 1.0);
  vel[i] = vec4f(vEdge + spreadV + vec3f(0.0, -P.b.y * tau, 0.0), tau);
}
`;

export const shiftWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read_write> pos : array<vec4f>;
${head}
  pos[i] = vec4f(pos[i].xyz - P.shift.xyz, pos[i].w);
}
`;

// Anisotropic kernels (Yu & Turk 2013) after Particles4All's aniso_wgsl.js (MIT): over the support
// R = 2h, weights 1 − (r/R)³, Laplacian-smoothed centres (λ), the covariance's eigen-decomposition
// (6 Jacobi sweeps), axes clamped (kr, the stretch cap, a minimum), blended from a sphere by the
// neighbour count. Output per particle: the smoothed centre (w: alive) and the ellipsoid matrix G
// with |G (x − c)| = 1 on the surface (the splat scale folded in), plus its bounding radius.
export const anisoWGSL = /* wgsl */ `
@group(0) @binding(1) var<storage, read>       pred      : array<vec4f>;
@group(0) @binding(2) var<storage, read_write> smoothPos : array<vec4f>;
@group(0) @binding(3) var<storage, read>       cellStart : array<u32>;
@group(0) @binding(4) var<storage, read_write> gout      : array<vec4f>;

struct Eigen { a : mat3x3f, v : mat3x3f }
fn jacobi(aIn: mat3x3f) -> Eigen {
  var a = aIn;
  var v = mat3x3f(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0);
  for (var sweep = 0; sweep < 6; sweep++) {
    for (var p = 0; p < 2; p++) {
      for (var q = p + 1; q < 3; q++) {
        let apq = a[q][p];
        if (abs(apq) < 1.0e-14) { continue; }
        let theta = (a[q][q] - a[p][p]) / (2.0 * apq);
        var t = sign(theta) / (abs(theta) + sqrt(theta * theta + 1.0));
        if (theta == 0.0) { t = 1.0; }
        let cth = 1.0 / sqrt(t * t + 1.0);
        let s = t * cth;
        var r = mat3x3f(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0);
        r[p][p] = cth; r[q][q] = cth;
        r[q][p] = s;   r[p][q] = -s;
        a = transpose(r) * a * r;
        v = v * r;
      }
    }
  }
  var e : Eigen;
  e.a = a; e.v = v;
  return e;
}
${head}
  let xi = pred[i].xyz;
  let rIso = ANISO_RISO;                 // sphere radius (m)
  if (pred[i].w < 0.5) {
    smoothPos[i] = vec4f(xi, 0.0);
    gout[i * 2u] = vec4f(0.0); gout[i * 2u + 1u] = vec4f(0.0);
    return;
  }
  let R = 2.0 * P.a.y;
  var sd = vec3f(0.0);
  var m2 = mat3x3f(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
  var wsum = 0.0;
  var n = 0.0;
  ${cells('xi', 2, /* wgsl */ `
          let pj = pred[j];
          let d = pj.xyz - xi;
          let r2 = dot(d, d);
          if (r2 >= R * R || pj.w < 0.5) { continue; }
          let t = sqrt(r2) / R;
          let w = 1.0 - t * t * t;
          sd += d * w;
          m2[0] += d * (d.x * w); m2[1] += d * (d.y * w); m2[2] += d * (d.z * w);
          wsum += w;
          n += 1.0;`)}
  let iso = 1.0 / rIso;
  if (wsum <= 0.0) {
    smoothPos[i] = vec4f(xi, 1.0);
    gout[i * 2u] = vec4f(iso, 0.0, 0.0, iso);
    gout[i * 2u + 1u] = vec4f(0.0, iso, rIso, n);
    return;
  }
  let dbar = sd / wsum;
  smoothPos[i] = vec4f(xi + dbar * ANISO_LAMBDA, 1.0);
  var cov = m2;
  cov[0] = cov[0] / wsum - dbar * dbar.x;
  cov[1] = cov[1] / wsum - dbar * dbar.y;
  cov[2] = cov[2] / wsum - dbar * dbar.z;
  let e = jacobi(cov);
  let Rm = e.v;
  let sig = max(vec3f(e.a[0][0], e.a[1][1], e.a[2][2]), vec3f(0.0));
  let s1 = max(sig.x, max(sig.y, sig.z));
  let sigT = max(sig, vec3f(s1 / ANISO_KR));
  // ks normalises the variance so a filled neighbourhood comes out ≈ 1 (Particles4All: 0.15 R²).
  var ext = sigT / (0.15 * R * R);
  ext = ext / max(1.0, max(ext.x, max(ext.y, ext.z)) / ANISO_STRETCH);
  ext = max(ext, vec3f(ANISO_MINEXT));
  let axes = rIso * ext;
  let inv = 1.0 / axes;
  let Gan = Rm * mat3x3f(inv.x, 0.0, 0.0, 0.0, inv.y, 0.0, 0.0, 0.0, inv.z) * transpose(Rm);
  let w = smoothstep(ANISO_NEPS * 0.4, ANISO_NEPS * 1.6, n);
  let G0 = mix(vec3f(iso, 0.0, 0.0), Gan[0], vec3f(w));
  let G1 = mix(vec3f(0.0, iso, 0.0), Gan[1], vec3f(w));
  let G2 = mix(vec3f(0.0, 0.0, iso), Gan[2], vec3f(w));
  let bound = mix(rIso, rIso * max(ext.x, max(ext.y, ext.z)), w);
  gout[i * 2u] = vec4f(G0.x, G1.x, G2.x, G1.y);
  gout[i * 2u + 1u] = vec4f(G2.y, G2.z, bound, n);
}
`;
