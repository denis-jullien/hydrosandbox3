"""Record the reference values of the Gomboc `.foil` reader with the old reader of fcs-sandbox2.

The old reader is `fcs_vessels.importers.gomboc.foil.load_foil` in the repository fcs-sandbox2.
It needs aerosandbox and SciPy, so this script runs with the Python of the `ros` environment of
fcs-sandbox2 (the environment that holds `fcs-vessels`), not in this environment. It changes
nothing in fcs-sandbox2: `-B` stops the bytecode files, `-I` ignores the user site and
`PYTHONPATH`. Run it by hand from the root of hydrosandbox3:

    /home/denis/chGit/fcs-sandbox2/.pixi/envs/ros/bin/python -I -B \
        scripts/record_gomboc_reference.py [path of fcs-sandbox2]

It reads the two MiniPOC `.foil` files of fcs-sandbox2 with `load_foil(path, n_span=25)` and
writes `tests/importers/data/minipoc_fs2_stations.json`. For each wing: its name, the element it
reflects (or null), and for each station the span parameter `t`, `xyz_le` (body axes, the file
origin), `chord`, `twist_deg`, the name and the point count of the airfoil.

The old reader samples each element at `t = linspace(0, 1, n_span)`. A reflected wing has its
stations in the reverse order (`_mirror_y`), so its `t` runs from 1 to 0.
"""

import datetime
import hashlib
import importlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "importers" / "data" / "minipoc_fs2_stations.json"
DEFAULT_FS2 = Path("/home/denis/chGit/fcs-sandbox2")
ASSETS = Path("packages/fcs-vessels/src/fcs_vessels/assets/minipoc")
FILES = ("front_251017_v4.foil", "aft_251017_v5_5cm.foil")
N_SPAN = 25


def _wings(path: Path, load_foil: Any) -> dict[str, Any]:
    """The record of one file: its name and, for each wing of the old reader, its stations."""
    raw = path.read_bytes()
    elements = json.loads(raw)["Elements"]
    t = np.linspace(0.0, 1.0, N_SPAN)
    # The old reader puts the reflection of an element right after it.
    labels: list[tuple[str, str | None, np.ndarray]] = []
    for element in elements:
        labels.append((element["Name"], None, t))
        if element.get("DuplicatedAndReflected"):
            labels.append((element["DuplicatedAndReflectedName"], element["Name"], t[::-1]))

    name, wings = load_foil(path, n_span=N_SPAN)
    if [w.name for w in wings] != [label[0] for label in labels]:
        raise SystemExit(f"{path}: wing names {[w.name for w in wings]} differ from {labels}")
    records = []
    for wing, (wing_name, reflected_from, t_wing) in zip(wings, labels, strict=True):
        stations = [
            {
                "t": float(t_i),
                "xyz_le": [float(v) for v in xsec.xyz_le],
                "chord": float(xsec.chord),
                "twist_deg": float(xsec.twist),
                "airfoil": str(xsec.airfoil.name),
                "airfoil_points": len(xsec.airfoil.coordinates),
            }
            for t_i, xsec in zip(t_wing, wing.xsecs, strict=True)
        ]
        records.append({"name": wing_name, "reflected_from": reflected_from, "stations": stations})
    return {
        "file": path.name,
        "source_path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "name": name,
        "wings": records,
    }


def main() -> None:
    fs2 = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FS2
    foil = importlib.import_module("fcs_vessels.importers.gomboc.foil")
    commit = subprocess.run(
        ["git", "-C", str(fs2), "log", "-1", "--format=%H"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    record = {
        "recorded_by": "scripts/record_gomboc_reference.py",
        "reader": "fcs_vessels.importers.gomboc.foil.load_foil(path, n_span=25)",
        "reader_file": str(Path(str(foil.__file__)).resolve()),
        "fcs_sandbox2_commit": commit,
        "date": datetime.date.today().isoformat(),
        "n_span": N_SPAN,
        "axes": "xyz_le = (sweep + chord / 4, -y, -z) of the file, in the file origin; a "
        "reflected wing has -y of its element and its stations in the reverse order",
        "files": [_wings(fs2 / ASSETS / name, foil.load_foil) for name in FILES],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
