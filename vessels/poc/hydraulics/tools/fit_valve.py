"""Fit the D636 spool model (dead time -> rate limit -> 2nd order, as in the actuator sheets) to catalog points read
by eye from the D636 'size 03' step and frequency-response plots (Moog catalog Rev. D, local copy, CONFIDENTIAL)."""
import itertools, numpy as np

DT = 2e-6
# (amplitude fraction, f at -3 dB, f at -90 deg), read by eye; step: 0 -> 100 % reached at ~8 ms
POINTS = [(0.05, 230, 200), (0.25, 120, 150), (0.90, 45, 70)]


def sim(u, td, R, wn, z):
    nd = int(round(td / DT)); y = np.zeros_like(u); r = 0.0; x = v = 0.0
    for k in range(len(u)):
        uk = u[k - nd] if k >= nd else 0.0
        r += np.clip(uk - r, -R * DT, R * DT)
        a = wn * wn * (r - x) - 2 * z * wn * v; v += a * DT; x += v * DT
        y[k] = x
    return y


def gain_phase(A, f, p):
    n = int((4 / f) / DT); t = np.arange(n) * DT; y = sim(A * np.sin(2 * np.pi * f * t), *p)
    m = t >= 2 / f; s, c = np.sin(2 * np.pi * f * t[m]), np.cos(2 * np.pi * f * t[m])
    a, b = 2 * np.mean(y[m] * s), 2 * np.mean(y[m] * c)
    return 20 * np.log10(np.hypot(a, b) / A), -np.degrees(np.arctan2(b, a))


def cost(p, verbose=False):
    e = 0.0
    for A, f3, f90 in POINTS:
        g, _ = gain_phase(A, f3, p); _, ph = gain_phase(A, f90, p)
        e += ((g + 3) / 3) ** 2 + ((ph - 90) / 30) ** 2
        if verbose: print(f"  +-{A*100:.0f}%: gain at {f3} Hz {g:5.1f} dB (target -3), phase at {f90} Hz {ph:5.0f} deg (target -90)")
    y = sim(np.ones(int(0.012 / DT)), *p); t98 = np.argmax(y >= 0.98) * DT
    e += ((t98 - 8e-3) / 1e-3) ** 2
    if verbose: print(f"  step 0->100 %: 98 % at {t98*1e3:.1f} ms (target ~8), overshoot {100*(y.max()-1):.1f} %")
    return e


if __name__ == "__main__":
    best = None
    for td, R, fn, z in itertools.product([0.1e-3, 0.2e-3, 0.3e-3, 0.4e-3], [130, 140, 150], [260, 300, 340, 380], [0.7, 0.8, 0.9, 1.0]):
        c = cost((td, R, 2 * np.pi * fn, z))
        if best is None or c < best[0]: best = (c, td, R, fn, z)
    c, td, R, fn, z = best
    print(f"best: dead time {td*1e3:.1f} ms, rate {R / 10:.0f} %/ms (full stroke {1e3/R:.1f} ms), {fn} Hz, zeta {z}, cost {c:.2f}")
    cost((td, R, 2 * np.pi * fn, z), verbose=True)
