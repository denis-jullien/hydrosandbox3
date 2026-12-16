"""Write the saved projects of `vessels/` again from the craft files (stage 3, Task 9).

    pixi run python -m vessels.projects            # all crafts
    pixi run python -m vessels.projects kitefoil   # one craft

A saved project (`vessels/<craft>/project/`: `craft.json` and `solve.json`) is the written form of
the craft of the craft file `vessels/<craft>/<craft>.py` (design 7.5); it is written, never
edited by hand. The same in three lines of Python:

    loaded = hs.load("vessels/kitefoil/kitefoil.py", params={})
    project = hs.Project(sited(loaded.craft, SITE), sited(loaded.solve, SITE))
    project.save("vessels/kitefoil/project")

The project holds the values written in the craft file: `params={}` reads no params file
(`hs.load`). `sited` sets each declaration site to the path of the craft file in the repository:
a line of a file of this machine means nothing in a saved project. The documents hold the paths
of the outside files as the craft file writes them (`assets/...`, from the folder of the craft
file); `hs.Project.load` reads them from the parent of the project folder (`files_from`). Loading
the craft files opens no STEP file, so this takes about 1 s.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, cast

import hydrosandbox as hs

HERE = Path(__file__).resolve().parent
CRAFTS = ("minipoc", "kitefoil", "poc", "sifly")
"""The craft files of `vessels/`: `vessels/<name>/<name>.py`."""


def sited[T](obj: T, site: str) -> T:
    """`obj` made again from its document, with each `declared_at` set to `site`."""

    def replaced(value: object) -> object:
        if isinstance(value, dict):
            record = cast(dict[str, object], value)
            return {key: site if key == "declared_at" else replaced(item)
                    for key, item in record.items()}
        if isinstance(value, list):
            return [replaced(item) for item in cast(list[object], value)]
        return value

    return cast(T, hs.from_document(cast(dict[str, Any], replaced(hs.to_document(obj)))))


def project(name: str) -> hs.Project:
    """The project of the craft file `vessels/<name>/<name>.py`, each site set to that path."""
    site = f"vessels/{name}/{name}.py"
    loaded = hs.load(HERE / name / f"{name}.py", params={})  # the written values, no set
    if loaded.solve is None:
        raise hs.InvalidDefinition(f"{site} has no solve", data={"craft": name})
    return hs.Project(sited(loaded.craft, site), sited(loaded.solve, site))


def main(argv: list[str] | None = None) -> int:
    """Write the project of each craft named in `argv` (default: all of `CRAFTS`)."""
    names = (sys.argv[1:] if argv is None else argv) or list(CRAFTS)
    unknown = [name for name in names if name not in CRAFTS]
    if unknown:
        print(f"no craft file {', '.join(unknown)}; the crafts are {', '.join(CRAFTS)}",
              file=sys.stderr)
        return 2
    for name in names:
        folder = HERE / name / "project"
        project(name).save(folder)
        print(folder / "craft.json")
        print(folder / "solve.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
