"""Load the two saved craft of `vessels/`, and print the description and the gate table of each.

Run: `pixi run python examples/saved_craft.py [FOLDER]`

The projects are the files of `vessels/minipoc/project/` and `vessels/kitefoil/project/`, written
from the craft files (`vessels/projects.py`). The kitefoil is cut from the solids of its STEP file:
its first mesh needs the CAD kernel and about 75 s; with a folder of kept results (`FOLDER`, an
`hs.store.Store`) a second run cuts nothing.
"""

import sys
from collections.abc import Sequence
from pathlib import Path

import hydrosandbox as hs

VESSELS = Path(__file__).parents[1] / "vessels"
PROJECTS = (VESSELS / "minipoc" / "project", VESSELS / "kitefoil" / "project")
"""The saved projects, in the order of the printout."""


def main(folders: Sequence[Path] = PROJECTS, store: hs.store.Store | None = None) -> None:
    """For each saved project of `folders`: load it, print `hs.describe(...).text()`, make the
    mesh and print the gate table. `store`: the kept results of the solid parts, or None."""
    for folder in folders:
        project = hs.Project.load(folder)
        print(hs.describe(project.craft, project.solve, store=store).text())
        mesh = hs.mesh(project.craft, project.solve, store=store)
        print(mesh.report.table())
        print()


if __name__ == "__main__":
    main(store=hs.store.Store(Path(sys.argv[1])) if len(sys.argv) > 1 else None)
