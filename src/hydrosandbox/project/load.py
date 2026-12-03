"""The loader of a craft file (design 7.1, 7.4; stage 3, Task 9).

A craft file is a Python file with a function `craft(p: hs.Params) -> hs.Craft`. It can have a
second function `solve(p: hs.Params) -> hs.Solve`: the solve settings that the boat is used with
by default. Nothing happens at import: the file defines functions, and `hs.load` calls them.

`hs.load(path, params=None) -> hs.Loaded(craft, solve, params)`:

- It runs the file as Python. The code is compiled with the real path of the file, and it runs
  as a module whose name is outside the package (`MODULE_PREFIX`). So the declaration site of
  each object is a line of the craft file, and a relative path that the file gives to
  `hs.FoilFile`, `hs.SolidFile`, `hs.Reference` or `hs.OpenWater.read` is read from the folder of
  the craft file, not from the current folder (`hydrosandbox._site.caller_folder`). The module is
  in `sys.modules` only while the file runs (a dataclass of the file needs it); `hs.load` puts
  `sys.modules` back as it was. It does not change `sys.path` or the current folder: a craft file
  that imports another file of its folder is not supported in this stage.
- It calls `craft(p)` and then `solve(p)` (if the file has it) with one `hs.Params` object `p`.
- It gives `hs.Loaded`: the craft, the solve settings (None when the file has no `solve`) and the
  parameters that the two functions asked for (`Parameter` records, in the order of the asks).

The refusals (`InvalidDefinition`, the message names the file and the reason):

- a path that is not a file;
- a file with no function `craft`; a `craft` that is not a function; a file whose module holds
  an `hs.Craft` value after the module code runs (a craft made at import): a craft is made only
  by `craft(p)`. Other values at the top of the file (axes, a body, a part) are accepted.
- a `craft(p)` that does not give an `hs.Craft`, or a `solve(p)` that does not give an
  `hs.Solve`;
- a craft made with the default axes (ruling W9 of stage 3): the craft file must say in which
  axes it is written (`hs.Craft(..., axes=...)`; `axes=hs.Axes.BODY` for the body axes);
- `params` that are not None or an empty mapping, and (with `params` None) a file
  `<stem>.params.json` beside the craft file: the values of the parameters from outside the file
  are stage 4 (design 7.4). An empty mapping gives the values written in the file and does not
  read that file (design 7.4).

An error that the file raises (also a syntax error) comes back with the path and the line of the
craft file. An `HsError` keeps its class; another error becomes an `InvalidDefinition`. The data
of the error has `file` and `line` (None when no line of the file is in the traceback).

Parameters (design 7.4; stage 3: "the written value, checked and recorded"). `p.number(name,
value, *, low, high)` gives the written value `value` as a float. It refuses a value outside
`low` to `high`, and a second number with a name that was given before (in `craft` or in
`solve`). It records the name, the value, the range and the line of the craft file.
"""

from __future__ import annotations

import os
import sys
import types
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from hydrosandbox._checks import check_name, check_range, check_real, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft, axes_given
from hydrosandbox.errors import DuplicateName, HsError, InvalidDefinition
from hydrosandbox.mesh.solve import Solve

__all__ = ["MODULE_PREFIX", "Loaded", "Parameter", "Params", "load"]

MODULE_PREFIX = "hs_craft_file"
"""The start of the module name of a craft file while it runs: outside the package
(`hydrosandbox._site` takes the first frame outside the package as the site of an object)."""


@dataclass(frozen=True)
class Parameter:
    """A parameter that a craft file asked for (`Params.number`): its name, its value, its range
    `low` to `high` and the line of the craft file that asked for it."""

    name: str
    value: float
    low: float
    high: float
    declared_at: str = field(default="", compare=False, repr=False)


class Params:
    """The parameters of a craft file: `hs.load` gives one `Params` to `craft(p)` and to
    `solve(p)`. In stage 3 a number is the value written in the file, checked and recorded
    (module docstring)."""

    def __init__(self) -> None:
        self._records: list[Parameter] = []

    def number(self, name: str, value: float, *, low: float, high: float) -> float:
        """The value of the parameter `name`: in stage 3 the written `value`, as a float. Refuse a
        value outside `low` to `high` (`low < high`) and a name that was given before."""
        site = caller_site()
        check_name("parameter", name, site)
        owner = owner_text("parameter", name)
        given = check_real(owner, "value", value, site)
        limits = (check_real(owner, "low", low, site), check_real(owner, "high", high, site))
        check_range(owner, "low, high", limits, site)
        if not limits[0] <= given <= limits[1]:
            raise refused(owner, f"value {given:g} is outside its range {limits[0]:g} to "
                          f"{limits[1]:g}", site, field="value", value=given, low=limits[0],
                          high=limits[1])
        before = [each for each in self._records if each.name == name]
        if before:
            raise DuplicateName(
                f"{owner}: the name is given two times, at {before[0].declared_at} and at "
                f"{site}; give each parameter its own name",
                data={"owner": owner, "name": name, "sites": [before[0].declared_at, site]},
            )
        self._records.append(Parameter(name, given, limits[0], limits[1], declared_at=site))
        return given

    @property
    def records(self) -> tuple[Parameter, ...]:
        """The parameters given so far, in the order of the asks."""
        return tuple(self._records)

    def __repr__(self) -> str:
        return f"Params({', '.join(each.name for each in self._records)})"


@dataclass(frozen=True)
class Loaded:
    """What `hs.load` gives: the craft, the solve settings of the file (None when the file has
    no `solve`) and the parameters that the file asked for."""

    craft: Craft
    solve: Solve | None
    params: tuple[Parameter, ...]


def load(path: str | os.PathLike[str], params: Mapping[str, float] | None = None) -> Loaded:
    """Run the craft file `path` and give its craft, its solve settings and its parameters
    (module docstring). `params`: None or an empty mapping gives the values written in the file;
    other values are stage 4 and are refused."""
    site, owner = caller_site(), "hs.load"
    if not isinstance(path, str | os.PathLike) or not os.fspath(path):
        raise refused(owner, f"path={path!r} is not a path", site, field="path")
    file = Path(os.fspath(path)).expanduser().resolve()
    if not file.is_file():
        raise refused(owner, f"there is no file at {os.fspath(path)!r} ({file})", site,
                      field="path", path=os.fspath(path), file=str(file))
    _check_params(params, file, site)
    module, code = _compiled(file)
    with _module_while_running(module):
        return _loaded(file, module, code)


def _loaded(file: Path, module: types.ModuleType, code: types.CodeType) -> Loaded:
    """Run the module code, call `craft(p)` and `solve(p)`, check what they give."""
    try:
        exec(code, module.__dict__)  # noqa: S102 (to run the craft file is the task of hs.load)
    except Exception as error:
        raise _located(error, file) from error
    namespace = module.__dict__
    made_at_import = [name for name, value in namespace.items() if isinstance(value, Craft)]
    if made_at_import:
        raise _refused(file, "a craft is made only by `craft(p: hs.Params) -> hs.Craft`: the "
                       "module holds an hs.Craft value at its top "
                       f"({', '.join(made_at_import)})", names=made_at_import)
    craft_function = namespace.get("craft")
    if craft_function is None:
        raise _refused(file, "the craft file has no function `craft`; give `def craft(p: "
                       "hs.Params) -> hs.Craft`")
    if not callable(craft_function):
        raise _refused(file, f"`craft` is a {type(craft_function).__name__}, not a function; "
                       "give `def craft(p: hs.Params) -> hs.Craft`")
    solve_function = namespace.get("solve")
    if solve_function is not None and not callable(solve_function):
        raise _refused(file, f"`solve` is a {type(solve_function).__name__}, not a function; "
                       "give `def solve(p: hs.Params) -> hs.Solve` or no `solve`")
    p = Params()
    craft = _call(file, cast(Callable[[Params], object], craft_function), p)
    if not isinstance(craft, Craft):
        raise _refused(file, f"craft(p) gives a {type(craft).__name__}, not an hs.Craft")
    if not axes_given(craft):
        raise _refused(file, f"the craft {craft.name!r} (declared at {craft.declared_at}) has "
                       "the default axes; a craft file must say in which axes it is written: "
                       "give `axes=` to hs.Craft (hs.Axes.BODY for the body axes)",
                       field="axes")
    solve: Solve | None = None
    if solve_function is not None:
        given = _call(file, cast(Callable[[Params], object], solve_function), p)
        if not isinstance(given, Solve):
            raise _refused(file, f"solve(p) gives a {type(given).__name__}, not an hs.Solve")
        solve = given
    return Loaded(craft, solve, p.records)


def _check_params(params: object, file: Path, site: str) -> None:
    """Refuse values of the parameters from outside the file (stage 4, design 7.4)."""
    if params is not None:
        if isinstance(params, Mapping) and not params:
            return  # an empty mapping: the values written in the file (design 7.4)
        raise refused("hs.load", f"params={params!r}: this version does not read values of the "
                      "parameters from outside the craft file; give None or {} (the values "
                      "written in the file)",
                      site, field="params", file=str(file))
    sets = file.with_name(f"{file.stem}.params.json")
    if sets.exists():
        raise refused("hs.load", f"the file {sets} gives values of the parameters; this "
                      "version does not read it: move it away to use the values written in the "
                      "craft file", site, field="params", file=str(file), params_file=str(sets))


def _compiled(file: Path) -> tuple[types.ModuleType, types.CodeType]:
    """The module of `file` (a name outside the package) and its code, compiled with the real
    path of the file."""
    try:
        code = compile(file.read_text(encoding="utf-8"), str(file), "exec", dont_inherit=True)
    except (OSError, SyntaxError, ValueError) as error:
        raise _located(error, file) from error
    module = types.ModuleType(f"{MODULE_PREFIX}_{file.stem}")
    module.__file__ = str(file)
    return module, code


def _call(file: Path, function: Callable[[Params], object], p: Params) -> object:
    """`function(p)`; an error with the line of the craft file."""
    try:
        return function(p)
    except Exception as error:
        raise _located(error, file) from error


@contextmanager
def _module_while_running(module: types.ModuleType) -> Iterator[None]:
    """Put `module` in `sys.modules` under its name, and put back what was there after."""
    before = sys.modules.get(module.__name__)
    sys.modules[module.__name__] = module
    try:
        yield
    finally:
        if before is None:
            sys.modules.pop(module.__name__, None)
        else:
            sys.modules[module.__name__] = before


def _line_of(error: BaseException, file: Path) -> int | None:
    """The last line of `file` in the traceback of `error` (the line of a syntax error)."""
    if isinstance(error, SyntaxError) and error.filename == str(file):
        return error.lineno
    line: int | None = None
    trace = error.__traceback__
    while trace is not None:
        if trace.tb_frame.f_code.co_filename == str(file):
            line = trace.tb_lineno
        trace = trace.tb_next
    return line


def _located(error: Exception, file: Path) -> HsError:
    """`error` with the path and the line of the craft file in its message and its data."""
    line = _line_of(error, file)
    where = f"craft file {file}" + ("" if line is None else f", line {line}")
    if isinstance(error, HsError):
        data = {**error.data, "file": str(file), "line": line}
        try:
            return type(error)(f"{where}: {error.message}", data=data)
        except TypeError:  # a class with another constructor: the error as it is, in one class
            return InvalidDefinition(f"{where}: {error.message}",
                                     data={**data, "error": error.kind})
    text = error.msg if isinstance(error, SyntaxError) else str(error)
    return InvalidDefinition(f"{where}: {type(error).__name__}: {text}",
                             data={"file": str(file), "line": line,
                                   "error": type(error).__name__})


def _refused(file: Path, problem: str, **data: object) -> InvalidDefinition:
    return InvalidDefinition(f"craft file {file}: {problem}",
                             data={"owner": "hs.load", "file": str(file), **data})
