"""Margin cases on the reference sheets (scratch copies, inputs written per case). Results -> margins.md in a temporary folder (path printed).
Load given as a constant rod force F (+ retracts, the sheets' convention) = moment / lever:
  'rod side holds'  : the load pushes the rod out (F < 0), the cylinder holds by pulling (annulus side)
  'full bore holds' : the load pushes the rod in (F > 0), the cylinder holds by pushing (cap side)
Each case steps the surface so that the rod first moves AGAINST the load, then back WITH it.
Kinematics of the rev 2 input conversion (README, replay inputs): flap rod = 0.14 (sin15 - sin a) (rod in = + angle); rake/yaw rod = L (sin a_min + sin a)."""
import math, os, sys, tempfile, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import variant
OUT = tempfile.mkdtemp(prefix="poc_margins_")   # TMPDIR; the flatpak of hcli must see it
S15, S4, S35 = (math.sin(math.radians(v)) for v in (15, 4, 35))
KIN = {"flap": (lambda a: 0.14 * (S15 - math.sin(a)), lambda x: math.asin(S15 - x / 0.14), 0.14, +1),
       "rake": (lambda a: 0.98 * (S4 + math.sin(a)), lambda x: math.asin(x / 0.98 - S4), 0.98, -1),
       "yaw": (lambda a: 0.25 * (S35 + math.sin(a)), lambda x: math.asin(x / 0.25 - S35), 0.25, -1)}   # sign: d angle per rod-in
ACTS = ["flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S"]
BASE = {"flap": 2.0, "rake": 3.0, "yaw": 0.0}
T_STOP, T1, T2 = 4.6, 0.8, 2.7


def plan(kind, M, holds, step):
    """-> (base angle, step angle, rod force): rod moves against the load first."""
    L, sgn = KIN[kind][2], KIN[kind][3]
    F = (-1 if holds == "rod side" else 1) * M / L
    rod_in_first = holds == "rod side"          # load pushes out -> moving against it = rod in
    return BASE[kind], (sgn if rod_in_first else -sgn) * step, F


def write_inputs(case, moves):
    d = os.path.join(OUT, case, "inputs", "replay"); os.makedirs(d, exist_ok=True)
    t = np.array([0.0, T1, T1 + 1e-4, T2, T2 + 1e-4, T_STOP + 1])
    for an in ACTS:
        kind = an.split("_")[0]
        a0, da, F = moves.get(an, (BASE[kind], 0.0, 0.0))
        a = np.radians(np.array([0, 0, da, da, 0, 0]) + a0)
        np.savetxt(os.path.join(d, an + ".csv"), np.column_stack([t, [KIN[kind][0](v) for v in a], np.full(6, F)]),
                   delimiter=",", header="t,ref,force", comments="")
    return os.path.dirname(d)


def rates(t, x, kind, a0, da):
    ang = np.degrees([KIN[kind][1](v) for v in x]); res = []
    for t0, s, e in ((T1, a0, a0 + da), (T2, a0 + da, a0)):
        m = (t >= t0) & (t < t0 + 1.85); tt, aa = t[m], ang[m]; sg = np.sign(e - s)
        def cross(level):
            k = np.flatnonzero((aa - level) * sg >= 0)
            return tt[k[0]] if len(k) else np.nan
        t10, t90 = cross(s + 0.1 * (e - s)), cross(s + 0.9 * (e - s))
        res.append((abs(e - s) * 0.8 / (t90 - t10) if t90 > t10 else 0.0, t90 - t0, aa[-1] - e))
    return res


SIG = [f"{a}$rod_position#out#Value" for a in ACTS] + [f"{a}$sens_p_in#out#Value" for a in ACTS] + [
    "Supply$sens_p_junction#out#Value", "Supply$sens_q_pump#out#Value", "Supply$shaft_torque_Nm#out#Value",
    "Supply$sens_p_acc#out#Value", "Supply$sens_q_relief#out#Value"]


def run(name, moves, overrides=()):
    return variant.run(os.path.join(OUT, name, "work"), list(overrides), SIG, inputs=write_inputs(name, moves), stop=T_STOP)


def fmt(r):
    (r1, t1, e1), (r2, t2, e2) = r
    st = lambda v: "stall" if v == 0 else f"{v:.1f}"
    return f"{st(r1)} / {st(r2)}", f"{t1*1e3:.0f} / {t2*1e3:.0f}".replace("nan", "-"), f"{e1:+.2f}"


if __name__ == "__main__":
    P280 = ("poc_replay:p_set=28000000.0",)
    L = ["# Margin cases (CONFIDENTIAL, local). Reference sheets 2026-12-15 rev 2.", "",
         "Constant load; step at t = 0.8 s against the load, back at 2.7 s with it. Rate = mean rate 10-90 %. "
         "'stall' = did not reach 90 % within 1.85 s. Error = angle error 1.85 s after the step against the load.", ""]
    L += ["## Flap (10 deg step), 20 l/min valve", "",
          "| hinge moment | load side | p_set (bar) | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |",
          "|---|---|---|---|---|---|"]
    for M in (7.3e3, 9e3, 16e3):
        for holds in ("rod side", "full bore"):
            for ps, ov in ((250, ()), (280, P280)):
                a0, da, F = plan("flap", M, holds, 10.0)
                d, t = run(f"flap_{M/1e3:g}_{holds[:3]}_{ps}", {"flap_P": (a0, da, F), "flap_S": (a0, da, F)}, ov)
                c = fmt(rates(t, d["flap_P$rod_position#out#Value"], "flap", a0, da))
                L.append(f"| {M/1e3:g} kN.m | {holds} | {ps} | {c[0]} | {c[1]} | {c[2]} |"); print(L[-1], flush=True)
    L += ["", "Deck target: 10 deg/s at 16 kN.m.", "", "## Rake (5 deg step), 25 kN.m", "",
          "| valve | load side | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |", "|---|---|---|---|---|"]
    for q, ov in ((10, ()), (20, ("rake_actuator:q_nom=0.0003333333333333333", "rake_actuator:q_leak=1e-05"))):
        for holds in ("rod side", "full bore"):
            a0, da, F = plan("rake", 25e3, holds, 5.0)
            d, t = run(f"rake_{q}_{holds[:3]}", {"rake_P": (a0, da, F), "rake_S": (a0, da, F)}, ov)
            c = fmt(rates(t, d["rake_P$rod_position#out#Value"], "rake", a0, da))
            L.append(f"| {q} l/min | {holds} | {c[0]} | {c[1]} | {c[2]} |"); print(L[-1], flush=True)
    L += ["", "Deck target: 5 deg/s at 25 kN.m.", "", "## Yaw (20 deg step), 6 kN.m, 10 l/min valve", "",
          "| load side | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |", "|---|---|---|---|"]
    for holds in ("rod side", "full bore"):
        a0, da, F = plan("yaw", 6e3, holds, 20.0)
        d, t = run(f"yaw_{holds[:3]}", {"yaw_P": (a0, da, F), "yaw_S": (a0, da, F)})
        c = fmt(rates(t, d["yaw_P$rod_position#out#Value"], "yaw", a0, da))
        L.append(f"| {holds} | {c[0]} | {c[1]} | {c[2]} |"); print(L[-1], flush=True)
    L += ["", "Deck target: 10 deg/s at 6 kN.m.", "",
          "## All six step at once against their loads (flap 9 kN.m, rake 25 kN.m, yaw 6 kN.m; rod side holds)", "",
          "| p_set (bar) | min junction p (bar) | min accumulator p (bar) | max pump flow (l/min) | max relief flow (l/min) | "
          "shaft torque max / rms (N.m) | rate against: flap / rake / yaw (deg/s) | t90: flap / rake / yaw (ms) | min rake valve inlet (bar) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for ps, ov in ((250, ()), (280, P280)):
        mv = {a: plan(a.split("_")[0], {"flap": 9e3, "rake": 25e3, "yaw": 6e3}[a.split("_")[0]], "rod side",
                      {"flap": 10.0, "rake": 5.0, "yaw": 20.0}[a.split("_")[0]]) for a in ACTS}
        d, t = run(f"all_{ps}", mv, ov)
        rs = [rates(t, d[f"{a}$rod_position#out#Value"], a.split("_")[0], *mv[a][:2])[0] for a in ("flap_P", "rake_P", "yaw_P")]
        rr = [r[0] for r in rs]; t9 = "/".join(f"{r[1]*1e3:.0f}" for r in rs).replace("nan", "-")
        tq = d["Supply$shaft_torque_Nm#out#Value"]
        L.append(f"| {ps} | {d['Supply$sens_p_junction#out#Value'].min()/1e5:.0f} | {d['Supply$sens_p_acc#out#Value'].min()/1e5:.0f} | "
                 f"{d['Supply$sens_q_pump#out#Value'].max()*6e4:.1f} | {d['Supply$sens_q_relief#out#Value'].max()*6e4:.2f} | "
                 f"{tq.max():.1f} / {np.sqrt(np.mean(tq**2)):.1f} | {rr[0]:.1f} / {rr[1]:.1f} / {rr[2]:.1f} | {t9} | "
                 f"{d['rake_P$sens_p_in#out#Value'].min()/1e5:.0f} |"); print(L[-1], flush=True)
    L += ["", "Motor GVM142-075 (48 V, winding Z): 19 N.m continuous liquid-cooled (14 air-cooled), 50 N.m peak.", ""]
    open(os.path.join(OUT, "margins.md"), "w").write("\n".join(L) + "\n"); print("wrote", os.path.join(OUT, "margins.md"))
