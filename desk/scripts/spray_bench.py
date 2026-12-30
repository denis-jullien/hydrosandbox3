"""The bench of the desk's spray: `spray_bench.ts` in a Chrome of its own, one line for each run.

    pixi run -e ros python desk/scripts/spray_bench.py --folder <folder> ['<JSON list of runs>']

A run: {"dt": a pattern of frame times (d144, d60, d30, jit, tiny, rnd), "U": speed (m/s),
"chord": m, "struts": 1 to 8, "count": the pool, "boost": the intensity, "d": the spacing (m),
"edit": "ball" for a free flight}. The values of a line: the sub-steps of the last frame, the GPU
time of a frame (ms), the live particles (median), and the largest of the samples of: the sideways
speed (rms, 99 %, largest, m/s), the rms width (m), the height (m), and the count of particles
faster than 0.5 m/s sideways.
"""
import argparse
import functools
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"
sys.path.insert(0, str(HERE.parents[1] / "ros/scripts"))
import desk_gate

RUNS = [{"edit": "ball"}, *({"dt": dt} for dt in ("d144", "d60", "d30", "jit", "tiny", "rnd")),
        {"U": 9, "struts": 4}, {"dt": "rnd", "U": 15, "chord": 0.4, "struts": 2}]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("runs", nargs="?", type=json.loads, default=RUNS)
    a = ap.parse_args()
    folder = a.folder.resolve()
    www = folder / "www"
    www.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(WEB / "node_modules/.bin/esbuild"), str(HERE / "spray_bench.ts"),
                    "--bundle",
                    "--format=iife", "--log-level=error", f"--alias:$lib={WEB}/src/lib",
                    f"--outfile={www}/bench.js"],
                   cwd=WEB, env={**os.environ, "NODE_PATH": str(WEB / "node_modules")}, check=True)
    (www / "index.html").write_text(
        "<!doctype html><title>spray</title><script src=bench.js></script>")
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(www)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    chrome = desk_gate.Chrome(folder / "profile", folder / "chrome.log")
    failed = 0
    try:
        chrome.send("Runtime.enable")
        chrome.send("Page.enable")
        chrome.send("Emulation.setFocusEmulationEnabled", enabled=True)
        chrome.send("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/?fluidprof")
        end = time.monotonic() + 15.0
        while not chrome.evaluate("globalThis.ready === true"):
            if time.monotonic() > end:
                raise RuntimeError(f"the bench did not start: {chrome.errors}")
            time.sleep(0.1)
        for run in a.runs:
            r = chrome.evaluate(f"bench({json.dumps(run)})", 120.0)
            failed += bool(r["errs"])
            print(f"{json.dumps(run):58} sub {r['sub']:2} ms {r.get('ms', -1):.3f}",
                  f"live {r['live'][0]:5}",
                  f"| sideways {r['vzRms'][1]:.3f} {r['vzP99'][1]:.2f} {r['vzMax'][1]:.2f}",
                  f"| width {r['zRms'][1]:.3f} height {r['yMax'][1]:.2f} fast {r['fast'][1]}",
                  r["errs"] or "", flush=True)
    finally:
        chrome.close()
        server.shutdown()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
