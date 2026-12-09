"""Record the keys of the crafts with the default "wave" (stage 5 task 13) against the record."""

# Driver of the baseline change of 2026-12-09 (tests/baseline/rulings.md); it runs the reference
# flight of reference_boat (about 5 min). From the repository root:
#     pixi run python -m tests.baseline.changes.record_changed OUT.json
# It writes OUT.json (all crafts) and OUT.<craft>.json, then prints the changed, new and gone
# keys of each craft against tests/baseline/typed_crafts.json. apply_change.py reads OUT.json.
import json
import sys
import time
from pathlib import Path

from tests.wave_fixture import use_coarse_table

use_coarse_table()
from tests.baseline import record, update
from tests.baseline.crafts import HEIGHTS

out = Path(sys.argv[1])
names = sorted(HEIGHTS, key=lambda n: n == "reference_boat")  # the slow reference flight last
rec: dict[str, dict[str, object]] = {}
begin = time.perf_counter()
for name in names:
    start = time.perf_counter()
    found = record.record_of(name, flight=True)
    rec[name] = {key: record.stored(value) for key, value in found.items()}
    print(f"{name}: {len(found)} keys, {time.perf_counter() - start:.1f} s", flush=True)
    out.with_suffix(f".{name}.json").write_text(json.dumps(rec[name], indent=1) + "\n")
print(f"all: {time.perf_counter() - begin:.1f} s", flush=True)
out.write_text(json.dumps(rec, indent=1) + "\n")
old = json.loads(record.JSON_PATH.read_text())
for name, values in rec.items():
    before = old[name]
    changed = sorted(k for k in before if k in values and not update._same(before[k], values[k]))
    new = sorted(k for k in values if k not in before)
    gone = sorted(k for k in before if k not in values)
    fams: dict[str, list[int]] = {}
    for kind, keys in ((0, changed), (1, new), (2, gone)):
        for k in keys:
            fam = "/".join(k.split("/")[:2])
            fams.setdefault(fam, [0, 0, 0])[kind] += 1
    print(name, "changed", len(changed), "new", len(new), "gone", len(gone))
    for fam, c in sorted(fams.items()):
        print("   ", fam, c)
    print("    new:", new[:40])
    print("    gone:", gone[:40])
