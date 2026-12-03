"""Record the placed wings and the mounts of the MiniPOC, as the old plant (fcs-sandbox2) has them.

The old plant is `fcs_vessels.minipoc.cad.definition.load_minipoc_definition` in the repository
fcs-sandbox2. It needs aerosandbox and SciPy, so this script runs with the Python of the `ros`
environment of fcs-sandbox2, not in this environment. It changes nothing in fcs-sandbox2: `-B`
stops the bytecode files, `-I` ignores the user site and `PYTHONPATH`. Run it by hand from the
root of hydrosandbox3:

    /home/denis/chGit/fcs-sandbox2/.pixi/envs/ros/bin/python -I -B \
        scripts/record_minipoc_placement.py [path of fcs-sandbox2]

It writes `tests/vessels/data/minipoc_fs2_placement.json`:

- `wings`: for each wing of the old definition, its sections in body axes (x forward, y
  starboard, z down, metres): the leading edge and the trailing edge by the rule of the old
  plant (`fcs_sim.geometry.layout.xsec_le_te`), the chord and the twist in degrees.
- `mounts`: for each articulated wing, its chain of mounts, innermost first: the angle name,
  the hinge point and the unit axis.
- `motion`: one point of the starboard elevator, the rake and yaw angles, and the point moved by
  the chain of the old plant (`fcs_sim.ll_core.core`: for each mount, innermost first,
  `p <- R (p - hinge) + hinge`, with `R = rot_about_axis(axis, angle)`).

The tests of `tests/vessels/test_frozen_typed.py` compare the frozen typed MiniPOC
(`tests/data/crafts/minipoc_typed`) with these values. The file
holds no absolute path.
"""

import datetime
import importlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "vessels" / "data" / "minipoc_fs2_placement.json"
DEFAULT_FS2 = Path("/home/denis/chGit/fcs-sandbox2")
TEST_ANGLES = {"rake_S": 0.1, "yaw_S": 0.2}
TEST_OFFSET_M = (-0.05, 0.1, 0.3)
"""The test point: the hinge of the starboard mounts plus this offset (body axes, m)."""


def _vector(values: Any) -> list[float]:
    return [float(v) for v in np.asarray(values, dtype=float).reshape(-1)]


def main() -> None:
    fs2 = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FS2
    definition = importlib.import_module("fcs_vessels.minipoc.cad.definition")
    layout = importlib.import_module("fcs_sim.geometry.layout")
    rotations = importlib.import_module("fcs_sim.dynamics.rotations")
    commit = subprocess.run(
        ["git", "-C", str(fs2), "log", "-1", "--format=%H"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    craft = definition.load_minipoc_definition()

    wings: dict[str, Any] = {}
    for wing in craft.wings:
        le, te = layout.xsec_le_te(wing.xsecs, name=wing.name)
        wings[wing.name] = {
            "le_m": [_vector(row) for row in le],
            "te_m": [_vector(row) for row in te],
            "chord_m": [float(xs.chord) for xs in wing.xsecs],
            "twist_deg": [float(xs.twist) for xs in wing.xsecs],
        }

    mounts: dict[str, Any] = {}
    chains: dict[str, Any] = {}
    for wing, chain in craft.articulations:
        chains[wing.name] = chain
        mounts[wing.name] = [
            {"angle": str(m.angle_ref), "hinge_m": _vector(m.hinge_xyz), "axis": _vector(m.axis)}
            for m in chain
        ]

    chain = chains["elev_S"]
    point = np.asarray(chain[0].hinge_xyz, dtype=float) + np.asarray(TEST_OFFSET_M)
    moved = point.copy()
    for mount in chain:  # innermost first, as fcs_sim.ll_core.core moves a wing
        turn = np.asarray(rotations.rot_about_axis(np.asarray(mount.axis), TEST_ANGLES[
            mount.angle_ref]), dtype=float)
        hinge = np.asarray(mount.hinge_xyz, dtype=float)
        moved = (moved - hinge) @ turn.T + hinge

    record = {
        "recorded_by": "scripts/record_minipoc_placement.py",
        "definition": "fcs_vessels.minipoc.cad.definition.load_minipoc_definition()",
        "edges": "fcs_sim.geometry.layout.xsec_le_te (body FSD)",
        "chain": "fcs_sim.ll_core.core: p <- R (p - hinge) + hinge per mount, innermost first; "
        "R = fcs_sim.dynamics.rotations.rot_about_axis(axis, angle)",
        "fcs_sandbox2_commit": commit,
        "date": datetime.date.today().isoformat(),
        "axes": "body: x forward, y starboard, z down; metres",
        "wings": wings,
        "mounts": mounts,
        "motion": {
            "wing": "elev_S",
            "angles": TEST_ANGLES,
            "point_m": _vector(point),
            "moved_m": _vector(moved),
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
