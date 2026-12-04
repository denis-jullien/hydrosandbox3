"""The target of a command: a craft file or a saved project folder.

`load_target(path)` reads the craft of the path that a person gives to `hs describe`, `check`,
`mesh` and the other commands on a craft:

- a folder is a saved project folder (`hs.Project.load`: `craft.json` and `solve.json`);
- a path that ends with `.py` is a craft file (`hs.load`). It takes the set in use of the params
  file `<stem>.params.json` beside it, when there is one;
- a path that does not exist is refused (`MissingKeys`), and another path (for example a YAML
  top file of before) is refused (`InvalidDefinition`). The two messages say "a craft file
  (.py) or a project folder".

An error of the craft file comes back from `hs.load` with the path and the line of the craft
file. The commands show it as each error: one line, exit code 2.

`solve_of(target, command)` gives the solve settings of the target. A craft file with no
`solve(p)` has none: a command that needs them (`check`, `mesh`, `status`) refuses it.
`shown_solve(target)` gives the solve settings of a command that shows the craft
(`distance`, `pose`, `export rhino`): for a craft file with no `solve(p)`, the display solve
(`hs.export.display_solve`), and the command says so with the line `DISPLAY_SOLVE`.

`head_line(target)` is the first line of the text of each command on a craft: the path as the
person gave it, its kind and, for a craft file, the values of its parameters (`values_of`: a set
of the params file or the values written in the craft file). The `--json` document of each such
command holds the name of that set under `"set"` (`target.set_name`; None for the written values
and for a project).

`as_given(document, target)` puts the path of the craft file as the person gave it in each site
of a document that a command prints: `hs.load` gives sites with the resolved path of this
machine.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from hydrosandbox.definition.craft import Craft
from hydrosandbox.errors import InvalidDefinition, MissingKeys
from hydrosandbox.export.scene import (
    DISPLAY_DT_S,
    DISPLAY_REFERENCE_SPEED_MS,
    DISPLAY_SPEED_RANGE_MS,
    display_solve,
)
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.project.load import Parameter, load
from hydrosandbox.project.project import Project

TARGET = ("a craft file (.py) or a project folder (it holds craft.json and solve.json). A craft "
          "file takes the set in use of its params file <stem>.params.json, when there is one")
"""The help text of the path argument of each command on a craft. It must hold no `%`:
argparse formats a help text with `%`."""

DISPLAY_SOLVE = (
    f"display solve: the craft file has no solve(p) (step {DISPLAY_DT_S * 1000.0:g} ms, "
    f"reference speed {DISPLAY_REFERENCE_SPEED_MS:g} m/s, range {DISPLAY_SPEED_RANGE_MS[0]:g} to "
    f"{DISPLAY_SPEED_RANGE_MS[1]:g} m/s)")
"""The solve line of a command that shows a craft file with no `solve(p)` (`shown_solve`)."""

_GIVE = "give a craft file (.py) or a project folder (it holds craft.json and solve.json)"


@dataclass(frozen=True)
class Target:
    """The craft of a path that a command was given.

    `craft`; `solve`: the solve settings (None for a craft file with no `solve(p)`; a project
    always has them); `path`: the path as the person gave it; `kind`: `"craft file"` or
    `"project"`. For a craft file, `params` holds the parameters that the file asked for (each
    with its value, range and written value) and `set_name` the name of the set of the params
    file that gave the values (None: the written values). A project has no parameters."""

    craft: Craft
    solve: Solve | None
    path: Path
    kind: Literal["craft file", "project"]
    params: tuple[Parameter, ...] = ()
    set_name: str | None = None


def load_target(path: Path) -> Target:
    """The craft of `path`: a craft file (`.py`) or a saved project folder (module docstring)."""
    if path.is_dir():
        project = Project.load(path)
        return Target(project.craft, project.solve, path, "project")
    if not path.exists():
        what = "craft file" if path.suffix == ".py" else "craft file (.py) or project folder"
        raise MissingKeys(f"there is no {what} at {path}; {_GIVE}", data={"path": str(path)})
    if path.suffix != ".py":
        raise InvalidDefinition(f"{path} is not a craft file (.py) or a project folder; {_GIVE}",
                                data={"path": str(path)})
    loaded = load(path)
    return Target(loaded.craft, loaded.solve, path, "craft file", loaded.params,
                  loaded.set_name)


def solve_of(target: Target, command: str) -> Solve:
    """The solve settings of `target`. Refuse a craft file with no `solve(p)`: `hs <command>`
    needs them."""
    if target.solve is None:
        raise InvalidDefinition(
            f"hs {command}: the craft file has no solve(p), and hs {command} needs the solve "
            f"settings; give `def solve(p: hs.Params) -> hs.Solve` in {target.path}",
            data={"path": str(target.path), "command": command},
        )
    return target.solve


def shown_solve(target: Target) -> tuple[Solve, bool]:
    """The solve settings that show `target`, and True when they are the display solve
    (`hs.export.display_solve`: a craft file with no `solve(p)`)."""
    if target.solve is None:
        return display_solve(), True
    return target.solve, False


def solve_line(target: Target, display: bool) -> str:
    """The line of a command that says which solve settings show `target`."""
    if display:
        return f"solve: {DISPLAY_SOLVE}"
    return ("solve: the solve(p) of the craft file" if target.kind == "craft file"
            else "solve: solve.json of the project")


def values_of(target: Target) -> str | None:
    """The values of the parameters of a craft file, as a text: the set of the params file or
    the written values. None for a project."""
    if target.kind != "craft file":
        return None
    if target.set_name is None:
        return "the values written in the craft file"
    return f"the set {target.set_name!r} of the params file"


def head_line(target: Target) -> str:
    """The first line of the text of a command on `target`: `"<path> (<kind>, <values>)"`; a
    project has no values (`values_of`)."""
    values = values_of(target)
    return f"{target.path} ({target.kind}" + ("" if values is None else f", {values}") + ")"


def solve_document(solve: Solve, display: bool) -> dict[str, Any]:
    """The solve settings that show a craft, as plain JSON data: `display` (True: the display
    solve), the step, the reference speed and the speed range."""
    return {"display": display, "dt_s": solve.dt_s, "reference_speed_ms": solve.reference_speed_ms,
            "speed_range_ms": list(solve.speed_range_ms)}


def as_given(document: dict[str, Any], target: Target) -> dict[str, Any]:
    """`document` with the path of the craft file of `target` in each `declared_at` as the
    person gave it, not as the resolved path of this machine. A project: `document` as it is
    (its sites are those of its files)."""
    if target.kind != "craft file":
        return document
    resolved, given = str(target.path.expanduser().resolve()), str(target.path)

    def shown(value: object) -> object:
        if isinstance(value, dict):
            record = cast(dict[str, object], value)
            return {key: _site(item, resolved, given) if key == "declared_at" else shown(item)
                    for key, item in record.items()}
        if isinstance(value, list):
            return [shown(item) for item in cast(list[object], value)]
        return value

    return cast(dict[str, Any], shown(document))


def _site(value: object, resolved: str, given: str) -> object:
    """A site with each `resolved` in it replaced by `given` (`path:line, turned to body axes`)."""
    return value.replace(resolved, given) if isinstance(value, str) else value
