"""Run poc_replay with sheet-parameter overrides in a scratch copy of models/ (the reference sheets are not touched).
Usage: python3 variant.py <workdir> sheet:param=value [...]  ->  prints yaw/rake/flap spool and position stats."""
import csv, os, re, shutil, subprocess, sys, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)


def run(work, overrides, signals, inputs=None, stop=None):
    if os.path.exists(work): shutil.rmtree(work)
    shutil.copytree(os.path.join(ROOT, "models"), os.path.join(work, "models")); os.symlink(inputs or os.path.join(ROOT, "inputs"), os.path.join(work, "inputs"))
    if stop:
        f = os.path.join(work, "models", "poc_replay.hmf"); s = open(f).read()
        open(f, "w").write(re.sub(r'stop="[^"]*"', f'stop="{stop}"', s, count=1).replace('numsamples="10500"', f'numsamples="{int(stop*2000)}"'))
    for ov in overrides:
        sheet, kv = ov.split(":", 1); k, v = kv.split("=", 1)
        f = os.path.join(work, "models", sheet + ".hmf"); s = open(f).read()
        s, n = re.subn(r'(<parameter name="%s" value=")[^"]*(")' % re.escape(k), r"\g<1>%s\2" % v, s, count=1)
        assert n == 1, ov; open(f, "w").write(s)
    out = os.path.join(work, "r.csv")
    subprocess.run([os.path.join(HERE, "hcli"), "-m", os.path.join(work, "models", "poc_replay.hmf"), "-s", "hmf",
                    "--resultsFullCSV", out, "--resultsCSVSort", "cols"], capture_output=True, text=True)
    rd = csv.reader(open(out)); head = next(rd); rows = []
    for r in rd:
        try: rows.append([float(x) for x in r])
        except ValueError: pass
    H = np.array(rows); c = {h: i for i, h in enumerate(head)}; m = H[:, c["Clock#out#Value"]] >= 0.6
    return {k: H[m, c[k]] for k in signals}, H[m, c["Clock#out#Value"]]


if __name__ == "__main__":
    sig = [f"{a}${s}" for a in ("yaw_P", "rake_P", "flap_P") for s in ("valve#xv#Value", "rod_position#out#Value", "sens_q_in#out#Value")]
    d, t = run(sys.argv[1], sys.argv[2:], sig)
    for a in ("yaw_P", "rake_P", "flap_P"):
        xv = d[f"{a}$valve#xv#Value"] / 0.5e-3 * 100; x = d[f"{a}$rod_position#out#Value"] * 1e3; q = d[f"{a}$sens_q_in#out#Value"] * 6e4
        print(f"  {a}: spool p50|.| {np.median(abs(xv)):5.1f} %  x range {x.max()-x.min():6.2f} mm  q_in mean {-q.mean():5.2f} l/min")
