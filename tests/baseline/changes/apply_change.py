"""Apply a ruled baseline change from a record file: the change of task 13 of stage 5 (2026-12-09,
the record of `record_changed`), the change of kernel joining (2026-12-10) and the change of fast
math V1 (2026-12-11), each from the record of `record.py --change sim/warp --out`."""

# Driver of the baseline change of 2026-12-09, of the change of kernel joining of 2026-12-10 and
# of the change of fast math V1 of 2026-12-11 (tests/baseline/rulings.md). From the repository
# root:
#     pixi run python -m tests.baseline.changes.apply_change RECORD.json PREFIX... [--write]
#         [--ruling TEXT]
# Step 1 (add): the keys that are new go in with their values (old keys keep their old values).
# Step 2 (change): the new values of the keys below the prefixes, with the ruling and digests.
# With no --write: dry runs of the two steps, on a copy of the file. `record.py --change` cannot
# do this in one run: the change mode refuses a new key below its prefixes, and the add mode
# refuses an old key that differs.
import argparse
import json
import shutil
import tempfile
from pathlib import Path

from tests.baseline import record, update

parser = argparse.ArgumentParser()
parser.add_argument("record")
parser.add_argument("prefixes", nargs="+")
parser.add_argument("--write", action="store_true")
parser.add_argument("--ruling", default="dry run")
args = parser.parse_args()

found = json.loads(Path(args.record).read_text())
path = record.JSON_PATH
old = json.loads(path.read_text())
first = {name: {k: old[name].get(k, v) for k, v in values.items()}
         for name, values in found.items()}
added = {name: sorted(k for k in values if k not in old[name]) for name, values in found.items()}
print("new keys:", {n: len(k) for n, k in added.items()}, "total", sum(map(len, added.values())))
if args.write:
    target = path
else:
    folder = Path(tempfile.mkdtemp())
    target = folder / path.name
    shutil.copy(path, target)
    if (path.parent / "rulings.md").exists():
        shutil.copy(path.parent / "rulings.md", folder / "rulings.md")
code = update.apply(target, first, prefixes=None)
print("add:", code)
if code:
    raise SystemExit(code)
code = update.apply(target, found, prefixes=[], change=args.prefixes, ruling=args.ruling)
print("change:", code)
raise SystemExit(code)
