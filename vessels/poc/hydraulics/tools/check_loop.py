"""Check the valve gain of the M7 loop in the sheets against a second calculation.
It runs poc_replay.hmf (short sea, 10.5 s) and, for each of the six actuators, calculates load_est, v_ext_full and
v_ret_full from the logged pressures p_VA and p_VB and the sheet parameters (Watton 2009, eq. 4.61 and 4.66, with the
return pressure). It uses the numbers of the sheet parameters, not the expressions of the blocks.
Usage: python3 check_loop.py [poc_replay.hmf]
Exit code 1 if, after 0.6 s, v_ext_full or v_ret_full differs by more than 1e-3 of its value with no load, or if v_full
is not that of the sign of speed_cmd.
The replay holds the yaws at 0 deg, so their speed_cmd has one sign; the flaps and the rakes have the two signs.
The log has a sample each 1 ms. The pressures of the yaws have a small oscillation at 311 Hz, which this rate does not
show exactly: that is the difference of 7e-4 of the yaws."""
import csv, math, os, sys, xml.etree.ElementTree as ET
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import hscratch
ACTS = ("flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S")
TOL, T_FROM = 1e-3, 0.6


def parameters(sheet):
    """name -> value of the sheet parameters of an .hmf file (plain numbers)."""
    system = ET.parse(sheet).getroot().find("system")
    return {p.get("name"): float(p.get("value")) for p in system.findall("parameters/parameter")}


def low_pass(t, u, w):
    """First-order low-pass of the samples u, from 0, with u linear between the samples (exact for that input)."""
    y = np.zeros_like(u)
    for k in range(1, len(t)):
        h = t[k] - t[k - 1]
        a, slope = math.exp(-w * h), (u[k] - u[k - 1]) / h if h else 0.0
        y[k] = u[k] - slope / w + a * (y[k - 1] - u[k - 1] + slope / w)
    return y


def main(top):
    out = os.path.join(hscratch.make("poc_loop_"), "replay.csv")
    hscratch.run_hcli(top, out)
    rows = csv.reader(open(out)); col = {h: i for i, h in enumerate(next(rows))}; data = []
    for row in rows:
        try: data.append([float(v) for v in row])
        except ValueError: pass          # the unit row
    data = np.array(data); t = data[:, col["Clock#out#Value"]]; late = t >= T_FROM
    ps, bad, seen = parameters(top)["p_set"], 0, set()          # the instances get p_set as ps_design
    for act in ACTS:
        def log(name): return data[:, col[f"{act}${name}#out#Value"]]
        p = parameters(os.path.join(os.path.dirname(top), act.split("_")[0] + "_actuator.hmf"))
        a1, a2, pt = math.pi / 4 * p["bore"]**2, math.pi / 4 * (p["bore"]**2 - p["rod"]**2), p["pt_design"]
        load = low_pass(t, log("p_VA") * a1 - log("p_VB") * a2, p["w_load"])
        def full(net): return p["q_nom"] * np.sqrt(np.maximum(net, p["n_min"] * ps * a2) / (p["dp_land"] * (a1**3 + a2**3)))
        net = {"v_ext_full": (ps * a1 - pt * a2, -load), "v_ret_full": (ps * a2 - pt * a1, load)}
        d_load = np.max(abs(log("load_est") - load)[late])
        text = [f"load_est {load[late].min():8.0f} to {load[late].max():7.0f} N, difference {d_load:6.1f} N"]
        ok = True
        for name, (no_load, part) in net.items():
            d = np.max(abs(log(name) - full(no_load + part))[late]) / full(no_load)
            ok &= bool(d <= TOL); text.append(f"{name} {d:.1e}")
        extends = log("speed_cmd") >= 0
        wrong = int(np.sum((log("v_full") != np.where(extends, log("v_ext_full"), log("v_ret_full")))[late]))
        ok &= wrong == 0; seen |= set(extends[late].tolist())
        text.append(f"v_full of the wrong direction: {wrong} samples (extend {np.mean(extends[late]):.0%})")
        print("OK  " if ok else "FAIL", act, "|", " | ".join(text)); bad += not ok
    if seen != {True, False}:
        print("FAIL no actuator moves in the two directions: v_full is not checked"); bad += 1
    print("the loop agrees with the equations" if not bad else f"{bad} check(s) failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "models", "poc_replay.hmf")))
