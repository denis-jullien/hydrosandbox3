"""Check the valve gain of the M7 loop in the sheets against a second calculation.
It runs a scratch copy of poc_replay.hmf (the first 5 s of the short sea) with a log each 0.1 ms and, for each of the
six actuators, calculates load_est, v_ext_full and v_ret_full from the logged pressures p_VA and p_VB and the sheet
parameters (Watton 2009, eq. 4.61 and 4.66, with the return pressure). It uses the numbers of the sheet parameters, not
the expressions of the blocks.
Usage: python3 check_loop.py [poc_replay.hmf]
Exit code 1 if, after 0.6 s, one of these is true for an actuator:
- load_est differs by more than 5 N (a choice; the right sheets of 2026-12-23 give 0.3 N);
- v_ext_full or v_ret_full differs by more than 1e-3 of its value with no load;
- v_full is not that of the sign of speed_cmd;
- a flap or a rake does not move in the two directions. The replay holds the yaws at 0 deg, so a yaw can have one sign of
  speed_cmd; its line then says "one direction only"."""
import csv, math, os, re, shutil, sys, xml.etree.ElementTree as ET
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import hscratch
ACTS = ("flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S")
TOL, TOL_LOAD_N, T_FROM, T_STOP, T_LOG = 1e-3, 5.0, 0.6, 5.0, 1e-4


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
    models = os.path.dirname(top); work = hscratch.make("poc_loop_")
    shutil.copytree(models, os.path.join(work, "models"))
    os.symlink(os.path.join(os.path.dirname(models), "inputs"), os.path.join(work, "inputs"))
    copy, out = os.path.join(work, "models", os.path.basename(top)), os.path.join(work, "replay.csv")
    text = open(copy).read()
    text, stops = re.subn(r'stop="[^"]*"', f'stop="{T_STOP}"', text, count=1)
    text, logs = re.subn(r'numsamples="[^"]*"', f'numsamples="{round(T_STOP / T_LOG)}"', text, count=1)
    if (stops, logs) != (1, 1): sys.exit(f"{top} has no stop time or no number of log samples")
    open(copy, "w").write(text)
    hscratch.run_hcli(copy, out)
    rows = csv.reader(open(out)); col = {h: i for i, h in enumerate(next(rows))}; data = []
    for row in rows:
        try: data.append([float(v) for v in row])
        except ValueError: pass          # the unit row
    data = np.array(data); t = data[:, col["Clock#out#Value"]]; late = t >= T_FROM
    ps, bad = parameters(top)["p_set"], 0          # the instances get p_set as ps_design
    for act in ACTS:
        def log(name): return data[:, col[f"{act}${name}#out#Value"]]
        p = parameters(os.path.join(os.path.dirname(top), act.split("_")[0] + "_actuator.hmf"))
        a1, a2, pt = math.pi / 4 * p["bore"]**2, math.pi / 4 * (p["bore"]**2 - p["rod"]**2), p["pt_design"]
        load = low_pass(t, log("p_VA") * a1 - log("p_VB") * a2, p["w_load"])
        def full(net): return p["q_nom"] * np.sqrt(np.maximum(net, p["n_min"] * ps * a2) / (p["dp_land"] * (a1**3 + a2**3)))
        net = {"v_ext_full": (ps * a1 - pt * a2, -load), "v_ret_full": (ps * a2 - pt * a1, load)}
        d_load = np.max(abs(log("load_est") - load)[late])
        text = [f"load_est {load[late].min():8.0f} to {load[late].max():7.0f} N, difference {d_load:7.3f} N"]
        ok = bool(d_load <= TOL_LOAD_N)
        for name, (no_load, part) in net.items():
            d = np.max(abs(log(name) - full(no_load + part))[late]) / full(no_load)
            ok &= bool(d <= TOL); text.append(f"{name} {d:.1e}")
        extends = log("speed_cmd") >= 0
        wrong = int(np.sum((log("v_full") != np.where(extends, log("v_ext_full"), log("v_ret_full")))[late]))
        both = bool(np.any(extends[late]) and np.any(~extends[late]))
        ok &= wrong == 0 and (both or act.startswith("yaw"))
        text.append(f"v_full of the wrong direction: {wrong} samples (extend {np.mean(extends[late]):.0%}, " + ("two directions)" if both else "one direction only)"))
        print("OK  " if ok else "FAIL", act, "|", " | ".join(text)); bad += not ok
    print("the loop agrees with the equations" if not bad else f"{bad} check(s) failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "models", "poc_replay.hmf")))
