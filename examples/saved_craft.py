"""Load the two saved craft of `vessels/`, and print the description and the gate table of each.

Run: `pixi run python examples/saved_craft.py`

The projects are the files of `vessels/minipoc/project/` and `vessels/kitefoil/project/`. This
example only reads them: it does not need the CAD kernel.
"""

from pathlib import Path

import hydrosandbox as hs

VESSELS = Path(__file__).parents[1] / "vessels"
PROJECTS = (VESSELS / "minipoc" / "project", VESSELS / "kitefoil" / "project")
"""The saved projects, in the order of the printout."""


def main() -> None:
    """For each saved project: load it, print `hs.describe(...).text()`, make the mesh with the
    import report (gate `source_position` included) and print the gate table."""
    for folder in PROJECTS:
        project = hs.Project.load(folder)
        print(hs.describe(project.vessel, project.solve, project.import_report).text())
        mesh = hs.mesh(project.vessel, project.solve, import_report=project.import_report)
        print(mesh.report.table())
        print()


if __name__ == "__main__":
    main()
