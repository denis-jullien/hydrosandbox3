"""Regression check of the reference sheets: run models/poc_replay.hmf (short-sea replay, 10.5 s) with hopsancli,
compare key signals (min / mean / max after 0.6 s) with tools/reference_short_sea.json.
Usage: python3 check.py            compare (exit 1 on a difference above tolerance)
       python3 check.py --update   store the current results as the reference (after an intended change)
"""
import csv, json, os, subprocess, sys, tempfile, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REF = os.path.join(HERE, "reference_short_sea.json")
SIG = {"p_junction_bar": ("Supply$sens_p_junction#out#Value", 1e-5), "p_suction_bar": ("Supply$sens_p_suction#out#Value", 1e-5),
       "p_return_bar": ("Supply$sens_p_return#out#Value", 1e-5), "q_pump_lpm": ("Supply$sens_q_pump#out#Value", 6e4),
       "q_relief_lpm": ("Supply$sens_q_relief#out#Value", 6e4),
       **{f"{a}_p_in_bar": (f"{a}$sens_p_in#out#Value", 1e-5) for a in ("flap_P", "flap_S", "rake_P", "rake_S")},
       **{f"{a}_x_mm": (f"{a}$rod_position#out#Value", 1e3) for a in ("flap_P", "flap_S", "rake_P", "rake_S")},
       **{f"{a}_p_in_bar": (f"{a}$sens_p_in#out#Value", 1e-5) for a in ("yaw_P", "yaw_S")},
       **{f"{a}_x_mm": (f"{a}$rod_position#out#Value", 1e3) for a in ("yaw_P", "yaw_S")},
       "shaft_torque_Nm": ("Supply$shaft_torque_Nm#out#Value", 1.0), "shaft_power_kW": ("Supply$shaft_power_W#out#Value", 1e-3)}
TOL = 1e-3      # relative to the signal range


def run():
    out = os.path.join(tempfile.mkdtemp(prefix="poc_check_"), "check_replay.csv")   # TMPDIR; the flatpak of hcli must see it
    r = subprocess.run([os.path.join(HERE, "hcli"), "-m", os.path.join(ROOT, "models", "poc_replay.hmf"), "-s", "hmf",
                        "--resultsFullCSV", out, "--resultsCSVSort", "cols"], capture_output=True, text=True)
    errs = [l for l in r.stdout.splitlines() if "Error" in l]
    if errs:
        sys.exit("\n".join(errs))
    rd = csv.reader(open(out)); head = next(rd); rows = []
    for row in rd:
        try: rows.append([float(v) for v in row])
        except ValueError: pass
    H = np.array(rows); col = {h: i for i, h in enumerate(head)}
    m = H[:, col["Clock#out#Value"]] >= 0.6
    res = {k: [float(f(H[m, col[c]] * sc)) for f in (np.min, np.mean, np.max)] for k, (c, sc) in SIG.items()}
    os.remove(out)
    return res


if __name__ == "__main__":
    res = run()
    if "--update" in sys.argv:
        json.dump(res, open(REF, "w"), indent=1); print("reference updated"); sys.exit(0)
    ref = json.load(open(REF)); bad = 0
    for k, v in res.items():
        if k not in ref:
            print(f"NEW  {k:16s} min/mean/max {v[0]:9.3f} {v[1]:9.3f} {v[2]:9.3f}"); bad += 1; continue
        r = ref[k]; span = max(abs(r[2] - r[0]), 1e-9)
        d = max(abs(a - b) for a, b in zip(v, r)) / span
        flag = "OK " if d <= TOL else "DIFF"; bad += d > TOL
        print(f"{flag} {k:16s} min/mean/max {v[0]:9.3f} {v[1]:9.3f} {v[2]:9.3f}   ref {r[0]:9.3f} {r[1]:9.3f} {r[2]:9.3f}")
    sys.exit(1 if bad else 0)
