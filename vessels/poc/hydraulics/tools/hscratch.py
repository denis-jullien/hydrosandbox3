"""Temporary folders and the Hopsan command line for the tools.

The flatpak of Hopsan sees the home folder only. It has its own /tmp. A temporary folder of the host
(TMPDIR, /tmp) is not visible to it, and hopsancli then writes no file. This module makes the temporary
folders in the cache folder of the user (~/.cache/poc_hydraulics) and deletes them when the tool ends.
hopsancli writes hopsan_logfile.txt into its current folder: run_hcli uses the folder of the output file.
"""
import atexit, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(os.path.expanduser("~"), ".cache", "poc_hydraulics")


def make(prefix):
    """Make a temporary folder that the flatpak sees. It is deleted when the Python process ends."""
    os.makedirs(BASE, exist_ok=True)
    path = tempfile.mkdtemp(prefix=prefix, dir=BASE)
    atexit.register(shutil.rmtree, path, ignore_errors=True)
    return path


def run_hcli(model, out_csv):
    """Run hopsancli on `model` (absolute path); write the results to `out_csv`.
    The current folder is the folder of `out_csv`, so the log file stays there. Stop with a clear message
    if the command fails, prints an error or writes no file."""
    r = subprocess.run([os.path.join(HERE, "hcli"), "-m", model, "-s", "hmf", "--resultsFullCSV", out_csv,
                        "--resultsCSVSort", "cols"], capture_output=True, text=True, cwd=os.path.dirname(out_csv))
    errs = [ln for ln in r.stdout.splitlines() if "Error" in ln]
    if r.returncode or errs or not os.path.exists(out_csv):
        sys.exit(f"hopsancli failed (exit {r.returncode}); no result file {out_csv}\n" + "\n".join(errs) + r.stderr[-2000:])
