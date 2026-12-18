// CPU reference of one spectral wake band (tests only): the same maths as band.ts on small grids.
// State (η̂, φ̂) per mode in centred order: index q + m·nx ↔ k = ((q − nx/2)·2π/lx, (m − nz/2)·2π/lz),
// η(x_i) = Σ η̂ e^{ik·r_i} with r_i = i·dx (unnormalised inverse); nz = 1 is a 2D (x only) band.
import { G, GAMMA0, GAMMA_HIGH, RHO, SIGMA_TENSION, SPONGE_BETA, SPONGE_RING, splitWeights, spongeMask, type BandElement, type Split } from './params';

function fftLine(re: Float64Array, im: Float64Array, o: number, s: number, n: number, sign: number): void {
    for (let i = 1, j = 0; i < n; i++) {
        let bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            const a = o + i * s, b = o + j * s;
            const tr = re[a], ti = im[a];
            re[a] = re[b]; im[a] = im[b]; re[b] = tr; im[b] = ti;
        }
    }
    for (let len = 2; len <= n; len <<= 1) {
        const ang = (sign * 2 * Math.PI) / len, wr = Math.cos(ang), wi = Math.sin(ang), half = len >> 1;
        for (let i = 0; i < n; i += len) {
            let cr = 1, ci = 0;
            for (let k = 0; k < half; k++) {
                const a = o + (i + k) * s, b = o + (i + k + half) * s;
                const tr = re[b] * cr - im[b] * ci, ti = re[b] * ci + im[b] * cr;
                re[b] = re[a] - tr; im[b] = im[a] - ti;
                re[a] += tr; im[a] += ti;
                const ncr = cr * wr - ci * wi;
                ci = cr * wi + ci * wr;
                cr = ncr;
            }
        }
    }
}

/** 2D FFT (x fastest), unnormalised, natural order; sign −1 forward, +1 inverse. */
export function fft2(re: Float64Array, im: Float64Array, nx: number, nz: number, sign: number): void {
    if (nx > 1) for (let j = 0; j < nz; j++) fftLine(re, im, j * nx, 1, nx, sign);
    if (nz > 1) for (let i = 0; i < nx; i++) fftLine(re, im, i, nx, nz, sign);
}

export interface RefOptions { depth?: number; gamma0?: number; gammaHigh?: number; split?: Split; rho?: number }
export interface Forcing { Pr: Float64Array; Pi: Float64Array; Qr: Float64Array; Qi: Float64Array }

export class RefBand {
    readonly lx: number;
    readonly lz: number;
    readonly er: Float64Array;
    readonly ei: Float64Array;
    readonly pr: Float64Array;
    readonly pi: Float64Array;
    private readonly kx: Float64Array;
    private readonly kz: Float64Array;
    private readonly kk: Float64Array;
    /** Modes held at 0: k = 0 (the mean level) and the Nyquist row / column (its own Hermitian
     *  partner: a shift would make it complex, and the sponge's unpacking then mixes η and φ). */
    private readonly dead: Uint8Array;
    private readonly K: Float64Array;
    private readonly w: Float64Array;
    /** g + σk²/ρ per mode (the restoring term with capillarity). */
    private readonly ge: Float64Array;
    private readonly gamma0: number;
    private readonly gammaHigh: number;
    private readonly split: Split;
    private readonly rho: number;
    private readonly kmax: number;

    constructor(readonly nx: number, readonly nz: number, readonly dx: number, o: RefOptions = {}) {
        this.lx = nx * dx;
        this.lz = nz * dx;
        const n = nx * nz;
        this.er = new Float64Array(n); this.ei = new Float64Array(n);
        this.pr = new Float64Array(n); this.pi = new Float64Array(n);
        this.kx = new Float64Array(n); this.kz = new Float64Array(n); this.kk = new Float64Array(n);
        this.dead = new Uint8Array(n);
        this.K = new Float64Array(n); this.w = new Float64Array(n); this.ge = new Float64Array(n);
        this.gamma0 = o.gamma0 ?? GAMMA0;
        this.gammaHigh = o.gammaHigh ?? GAMMA_HIGH;
        this.split = o.split ?? 'none';
        this.rho = o.rho ?? RHO;
        this.kmax = Math.PI / dx;
        const depth = o.depth ?? Infinity, cx = nx >> 1, cz = nz >> 1;
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx;
            const kx = ((q - cx) * 2 * Math.PI) / this.lx;
            const kz = nz > 1 ? ((m - cz) * 2 * Math.PI) / this.lz : 0;
            const k = Math.hypot(kx, kz);
            const K = k * (Number.isFinite(depth) ? Math.tanh(k * depth) : 1);
            const ge = G + (SIGMA_TENSION * k * k) / this.rho;
            this.kx[i] = kx; this.kz[i] = kz; this.kk[i] = k; this.K[i] = K; this.ge[i] = ge; this.w[i] = Math.sqrt(K * ge);
            this.dead[i] = k === 0 || (nx > 1 && q === 0) || (nz > 1 && m === 0) ? 1 : 0;
        }
    }

    index(q: number, m: number): number {
        return q + m * this.nx;
    }

    omega(i: number): number {
        return this.w[i];
    }

    /** The elements' spectra (pressure P̂, volume source Q̂), split-weighted, per unit box area;
     *  elements with k·h > cullKH skipped per mode (the GPU's depth-sorted cut, CULL_KH). */
    forcing(els: readonly BandElement[], cullKH = Infinity): Forcing {
        const n = this.nx * this.nz, area = this.lx * this.lz;
        const F = { Pr: new Float64Array(n), Pi: new Float64Array(n), Qr: new Float64Array(n), Qi: new Float64Array(n) };
        for (let i = 0; i < n; i++) {
            const k = this.kk[i];
            if (this.dead[i]) continue;
            const wgt = this.split === 'none' ? 1 : splitWeights(k)[this.split];
            if (wgt === 0) continue;
            for (const e of els) {
                if (k * e.h > cullKH) continue;
                const amp = (wgt * Math.exp(-k * e.h - 0.5 * k * k * e.sigma * e.sigma)) / area;
                const ph = -(this.kx[i] * e.rx + this.kz[i] * e.rz);
                const c = Math.cos(ph) * amp, s = Math.sin(ph) * amp;
                F.Pr[i] += e.sP * c; F.Pi[i] += e.sP * s;
                F.Qr[i] += e.sQ * c; F.Qi[i] += e.sQ * s;
            }
        }
        return F;
    }

    /** One substep (Strang): half kick → exact rotation by ω·dt → half kick → damping. `phase`: the
     *  elements' offset (m) from the positions `F` was built at; `sweep`: their velocity, the kick
     *  averaged over the substep (sinc(k·v·dt/2)). */
    step(F: Forcing, dt: number, phase?: { dx: number; dz: number }, sweep?: { vx: number; vz: number }): void {
        const n = this.nx * this.nz, h = 0.5 * dt, rho = this.rho;
        for (let i = 0; i < n; i++) {
            const k = this.kk[i];
            if (this.dead[i]) { this.er[i] = this.ei[i] = this.pr[i] = this.pi[i] = 0; continue; }
            let Pr = F.Pr[i], Pi = F.Pi[i], Qr = F.Qr[i], Qi = F.Qi[i];
            if (phase) {
                const ph = -(this.kx[i] * phase.dx + this.kz[i] * phase.dz), c = Math.cos(ph), s = Math.sin(ph);
                [Pr, Pi] = [Pr * c - Pi * s, Pr * s + Pi * c];
                [Qr, Qi] = [Qr * c - Qi * s, Qr * s + Qi * c];
            }
            if (sweep) {
                // The source moves at v through the substep: its time-averaged spectrum, sinc(k·v·dt/2).
                const x = 0.5 * dt * (this.kx[i] * sweep.vx + this.kz[i] * sweep.vz);
                const s = Math.abs(x) < 1e-9 ? 1 : Math.sin(x) / x;
                Pr *= s; Pi *= s; Qr *= s; Qi *= s;
            }
            let er = this.er[i] + h * Qr, ei = this.ei[i] + h * Qi;
            let pr = this.pr[i] - (h * Pr) / rho, pi = this.pi[i] - (h * Pi) / rho;
            const w = this.w[i], a = this.K[i] / w, c = Math.cos(w * dt), s = Math.sin(w * dt);
            const er2 = er * c + a * pr * s, ei2 = ei * c + a * pi * s;
            const pr2 = pr * c - (er * s) / a, pi2 = pi * c - (ei * s) / a;
            er = er2 + h * Qr; ei = ei2 + h * Qi;
            pr = pr2 - (h * Pr) / rho; pi = pi2 - (h * Pi) / rho;
            const d = Math.exp(-(this.gamma0 + this.gammaHigh * (k / this.kmax) ** 4) * dt);
            this.er[i] = er * d; this.ei[i] = ei * d; this.pr[i] = pr * d; this.pi[i] = pi * d;
        }
    }

    /** The origin moved by (dx, dz): the field, fixed in the world, shifts by −(dx, dz) in the band. */
    shift(dx: number, dz: number): void {
        const n = this.nx * this.nz;
        for (let i = 0; i < n; i++) {
            const ph = this.kx[i] * dx + this.kz[i] * dz, c = Math.cos(ph), s = Math.sin(ph);
            [this.er[i], this.ei[i]] = [this.er[i] * c - this.ei[i] * s, this.er[i] * s + this.ei[i] * c];
            [this.pr[i], this.pi[i]] = [this.pr[i] * c - this.pi[i] * s, this.pr[i] * s + this.pi[i] * c];
        }
    }

    private nat(q: number, m: number): number {
        const { nx, nz } = this;
        return ((q - (nx >> 1) + nx) % nx) + ((m - (nz >> 1) + nz) % nz) * nx;
    }

    /** Absorb the outer ring: η + iφ to space (both real), the spray's landing impulses (N·s/m², x
     *  fastest: φ −= I/ρ), × mask, back, unpacked by symmetry. */
    sponge(beta = SPONGE_BETA, ring = SPONGE_RING, impulse?: Float64Array): void {
        const { nx, nz } = this, n = nx * nz;
        const re = new Float64Array(n), im = new Float64Array(n);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            re[j] = this.er[i] - this.pi[i];
            im[j] = this.ei[i] + this.pr[i];
        }
        fft2(re, im, nx, nz, +1);
        if (impulse) for (let j = 0; j < n; j++) im[j] -= impulse[j] / this.rho;
        for (let z = 0; z < nz; z++) for (let x = 0; x < nx; x++) {
            const mk = spongeMask(x / nx, beta, ring) * (nz > 1 ? spongeMask(z / nz, beta, ring) : 1);
            re[x + z * nx] *= mk;
            im[x + z * nx] *= mk;
        }
        fft2(re, im, nx, nz, -1);
        const inv = 1 / n;
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            const pj = ((nx - (j % nx)) % nx) + ((nz - Math.floor(j / nx)) % nz) * nx;
            const zr = re[j] * inv, zi = im[j] * inv, cr = re[pj] * inv, ci = im[pj] * inv;
            this.er[i] = (zr + cr) / 2; this.ei[i] = (zi - ci) / 2;
            this.pr[i] = (zi + ci) / 2; this.pi[i] = -(zr - cr) / 2;
        }
    }

    /** IFFT(|k|·η̂): the fold measure (the steepness a·k·cos of a sine; where waves fold, it exceeds ≈ 0.3). */
    fold(): Float64Array {
        const { nx, nz } = this, n = nx * nz, re = new Float64Array(n), im = new Float64Array(n);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            re[j] = this.er[i] * this.kk[i]; im[j] = this.ei[i] * this.kk[i];
        }
        fft2(re, im, nx, nz, +1);
        return re;
    }

    /** A pressure impulse I (N·s/m², physical): φ̂ −= Î/ρ. */
    kickImpulse(I: Float64Array): void {
        const { nx, nz } = this, n = nx * nz, re = Float64Array.from(I), im = new Float64Array(n);
        fft2(re, im, nx, nz, -1);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            if (this.dead[i]) continue;
            this.pr[i] -= re[j] / n / this.rho; this.pi[i] -= im[j] / n / this.rho;
        }
    }

    /** Physical η (x fastest). */
    eta(): Float64Array {
        const { nx, nz } = this, n = nx * nz;
        const re = new Float64Array(n), im = new Float64Array(n);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            re[j] = this.er[i]; im[j] = this.ei[i];
        }
        fft2(re, im, nx, nz, +1);
        return re;
    }

    /** Set η̂ from a physical η (φ̂ = 0). */
    fromEta(f: Float64Array): void {
        const { nx, nz } = this, n = nx * nz;
        const re = Float64Array.from(f), im = new Float64Array(n);
        fft2(re, im, nx, nz, -1);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            this.er[i] = re[j] / n; this.ei[i] = im[j] / n; this.pr[i] = 0; this.pi[i] = 0;
        }
    }

    energy(): number {
        let e = 0;
        for (let i = 0; i < this.er.length; i++)
            e += 0.5 * (this.ge[i] * (this.er[i] ** 2 + this.ei[i] ** 2) + this.K[i] * (this.pr[i] ** 2 + this.pi[i] ** 2));
        return e;
    }
}
