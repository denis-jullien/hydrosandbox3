"""Check the exported FMU against the sheets: same inputs (inputs/replay), pointwise comparison from t = 0.
Usage: python3 validate_fmu.py [fmu] [t_stop] [exchange step]     exit code 1 if a limit is exceeded.
The sheets read the CSV inputs with linear interpolation; the FMU driver holds each input over one exchange step, so
a small exchange step (default 0.1 ms) is used to compare the models and not the input hold."""
import csv, os, shutil, subprocess, sys, tempfile, zipfile, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
fmu = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "poc_fmu.fmu")
T = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
H = float(sys.argv[3]) if len(sys.argv) > 3 else 1e-4
work = tempfile.mkdtemp(prefix="validate_fmu_")   # TMPDIR; the flatpak of hcli must see it
zipfile.ZipFile(fmu).extractall(os.path.join(work, "fmu"))
so = os.path.join(work, "fmu", "binaries", "linux64"); [os.chmod(os.path.join(so, f), 0o755) for f in os.listdir(so)]
print(subprocess.run([sys.executable, os.path.join(HERE, "drive_fmu.py"), os.path.join(work, "fmu"), os.path.join(ROOT, "inputs", "replay"),
                      str(T), "2e-5", str(H)], capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1])
z = np.load(os.path.join(work, "fmu_run.npz")); names = list(z["names"]); t = z["t"]; Y = z["Y"]
out = os.path.join(work, "sheets.csv")
subprocess.run([os.path.join(ROOT, "tools", "hcli"), "-m", os.path.join(ROOT, "models", "poc_replay.hmf"), "-s", "hmf",
                "--resultsFullCSV", out, "--resultsCSVSort", "cols"], capture_output=True, check=True)
rd = csv.reader(open(out)); head = next(rd); rows = []
for r in rd:
    try: rows.append([float(v) for v in r])
    except ValueError: pass
S = np.array(rows); c = {h: i for i, h in enumerate(head)}; ts = S[:, c["Clock#out#Value"]]
ACTS = ("flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S")
pairs = [(f"out_{a}_x", f"{a}$rod_position#out#Value", 5e-5, "m") for a in ACTS]            # 0.05 mm
pairs += [(f"out_{a}_p_in", f"{a}$sens_p_in#out#Value", 3e5, "Pa") for a in ACTS]            # 3 bar
pairs += [("out_p_junction", "Supply$sens_p_junction#out#Value", 3e5, "Pa"), ("out_q_pump", "Supply$sens_q_pump#out#Value", 2e-5, "m3/s"),
          ("out_acc_gas_volume", "Supply$Accumulator_gas#Va#Value", 1e-5, "m3")]
k = np.searchsorted(t, ts[(ts > 0) & (ts <= T + 1e-9)] - 1e-9); tt = t[k]             # FMU samples at the sheet sample times
bad = 0
for o, h, lim, unit in pairs:
    yf = Y[k, names.index(o)]; ys = np.interp(tt, ts, S[:, c[h]]); d = abs(yf - ys); j = int(np.argmax(d))
    flag = "OK  " if d.max() <= lim else "FAIL"; bad += d.max() > lim
    print(f"{flag} {o:20s} max |FMU - sheets| {d.max():9.3g} {unit} at t = {tt[j]:.3f} s (limit {lim:g}), rms {np.sqrt(np.mean(d**2)):.3g}")
shutil.rmtree(work, ignore_errors=True)
print("FMU matches the sheets" if not bad else f"{bad} signal(s) outside the limits"); sys.exit(1 if bad else 0)
