"""The loader of a craft file (design 7.1, 7.4; stage 3, Task 9; stage 4, Task 6).

A craft file is a Python file with a function `craft(p: hs.Params) -> hs.Craft`. It can have a
second function `solve(p: hs.Params) -> hs.Solve`: the solve settings that the boat is used with
by default. Nothing happens at import: the file defines functions, and `hs.load` calls them.

`hs.load(path, params=None) -> hs.Loaded(craft, solve, params, path, set_name)`:

- It runs the file as Python. The code is compiled with the real path of the file, and it runs
  as a module whose name is outside the package (`MODULE_PREFIX`). So the declaration site of
  each object is a line of the craft file, and a relative path that the file gives to
  `hs.FoilFile`, `hs.SolidFile`, `hs.Reference` or `hs.OpenWater.read` is read from the folder of
  the craft file, not from the current folder (`hydrosandbox._site.caller_folder`). The module is
  in `sys.modules` only while the file runs (a dataclass of the file needs it); `hs.load` puts
  `sys.modules` back as it was. It does not change `sys.path` or the current folder: a craft file
  that imports another file of its folder is not supported in this stage.
- It calls `craft(p)` and then `solve(p)` (if the file has it) with one `hs.Params` object `p`.
- It gives `hs.Loaded`: the craft, the solve settings (None when the file has no `solve`), the
  parameters that the two functions asked for (`Parameter` records, in the order of the asks),
  the resolved path of the craft file and the name of the set of values that it used (None with
  no set).

The values of the parameters (design 7.4; ruling Y12 of the stage 4 plan). `params`:

- None: the set in use of the params file `<stem>.params.json` beside the craft file
  (`hydrosandbox.project.params`), when the file exists and its `use` is not null; else the
  values written in the craft file.
- a text: the set of that name of the params file.
- a mapping of parameter names to numbers: these values. It reads no params file. An empty
  mapping gives the values written in the craft file.

A parameter that the set or the mapping does not name takes its written value.

The refusals (`InvalidDefinition`, the message names the file and the reason):

- a path that is not a file, or a file whose name does not end with `.py`;
- a file with no function `craft`; a `craft` that is not a function; a file whose module holds
  an `hs.Craft` value after the module code runs (a craft made at import): a craft is made only
  by `craft(p)`. Other values at the top of the file (axes, a body, a part) are accepted.
- a `craft(p)` that does not give an `hs.Craft`, or a `solve(p)` that does not give an
  `hs.Solve`;
- a craft made with the default axes (ruling W9 of stage 3): the craft file must say in which
  axes it is written (`hs.Craft(..., axes=...)`; `axes=hs.Axes.BODY` for the body axes);
- `params` of another type; a set name with no params file, or that is not a set of the file
  (`UnknownKeys`, the message lists the sets); a params file that is not of the form (the whole
  file is checked, `hydrosandbox.project.params`); a mapping with a value that is not a finite
  real number;
- a value from outside that is outside the range of its parameter (with the parameter, the
  value, the range, the written value and the source of the value);
- a set or a mapping that names a parameter that `craft(p)` and `solve(p)` do not ask
  (`UnknownKeys`, the message gives the names of the parameters that exist). Only the set in use
  is checked against the asks.

An error that the file raises (also a syntax error) comes back with the path and the line of the
craft file. An `HsError` keeps its class; another error becomes an `InvalidDefinition`. The data
of the error has `file` and `line` (None when no line of the file is in the traceback).

Parameters (design 7.4). `p.number(name, value, *, low, high)` gives, as a float, the value from
outside the file when `hs.load` has one for `name`, else the written `value`. It refuses a written
value or a value from outside that is outside `low` to `high`, and a second number with a name
that was given before (in `craft` or in `solve`). It records the name, the value that it gave, the
range, the written value and the line of the craft file. `low` and `high` are keyword-only (design
7.4 writes them positional: a stated deviation of stage 3).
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
from hydrosandbox.errors import DuplicateName, HsError, InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.project.params import checked_values, params_path, read_params

__all__ = ["MODULE_PREFIX", "Loaded", "Parameter", "Params", "load"]

MODULE_PREFIX = "hs_craft_file"
"""The start of the module name of a craft file while it runs: outside the package
(`hydrosandbox._site` takes the first frame outside the package as the site of an object)."""


@dataclass(frozen=True)
class Parameter:
    """A parameter that a craft file asked for (`Params.number`): its name, the value that the
    craft got, its range `low` to `high`, the value written in the craft file (`written`) and
    the line of the craft file that asked for it."""

    name: str
    value: float
    low: float
    high: float
    written: float
    declared_at: str = field(default="", compare=False, repr=False)


class Params:
    """The parameters of a craft file: `hs.load` gives one `Params` to `craft(p)` and to
    `solve(p)`. `values`: the values from outside the file, by parameter name (None or empty:
    each number is its written value); `source` says where they come from, for the messages
    (module docstring)."""

    def __init__(self, values: Mapping[str, float] | None = None, *,
                 source: str = "the values of hs.Params") -> None:
        self._records: list[Parameter] = []
        self._values = checked_values({} if values is None else values, "hs.Params", "values")
        self._source = source

    def number(self, name: str, value: float, *, low: float, high: float) -> float:
        """The value of the parameter `name`, as a float: the value from outside the file when
        there is one, else the written `value`. Refuse a written value or a value from outside
        that is outside `low` to `high` (`low < high`), and a name that was given before."""
        site = caller_site()
        check_name("parameter", name, site)
        owner = owner_text("parameter", name)
        written = check_real(owner, "value", value, site)
        limits = (check_real(owner, "low", low, site), check_real(owner, "high", high, site))
        check_range(owner, "low, high", limits, site)
        if not limits[0] <= written <= limits[1]:
            raise refused(owner, f"value {written:g} is outside its range {limits[0]:g} to "
                          f"{limits[1]:g}", site, field="value", value=written, low=limits[0],
                          high=limits[1])
        before = [each for each in self._records if each.name == name]
        if before:
            raise DuplicateName(
                f"{owner}: the name is given two times, at {before[0].declared_at} and at "
                f"{site}; give each parameter its own name",
                data={"owner": owner, "name": name, "sites": [before[0].declared_at, site]},
            )
        used = self._values.get(name, written)
        if not limits[0] <= used <= limits[1]:
            raise refused(owner, f"value {used:g} from {self._source} is outside its range "
                          f"{limits[0]:g} to {limits[1]:g} (the craft file writes {written:g})",
                          site, field="value", value=used, low=limits[0], high=limits[1],
                          written=written, source=self._source)
        self._records.append(Parameter(name, used, limits[0], limits[1], written,
                                       declared_at=site))
        return used

    @property
    def source(self) -> str:
        """Where the values from outside come from (a text for the messages)."""
        return self._source

    def unasked(self) -> tuple[str, ...]:
        """The names of the values from outside that no `number` asked for, in text order."""
        asked = {each.name for each in self._records}
        return tuple(name for name in self._values if name not in asked)

    @property
    def records(self) -> tuple[Parameter, ...]:
        """The parameters given so far, in the order of the asks."""
        return tuple(self._records)

    def __repr__(self) -> str:
        return f"Params({', '.join(each.name for each in self._records)})"


@dataclass(frozen=True)
class Loaded:
    """What `hs.load` gives: the craft, the solve settings of the file (None when the file has
    no `solve`), the parameters that the file asked for (each with the value that it got), the
    resolved path of the craft file and the name of the set of the params file that gave the
    values (None: no set, the written values or a mapping)."""

    craft: Craft
    solve: Solve | None
    params: tuple[Parameter, ...]
    path: Path
    set_name: str | None


def load(path: str | os.PathLike[str],
         params: str | Mapping[str, float] | None = None) -> Loaded:
    """Run the craft file `path` and give its craft, its solve settings and its parameters
    (module docstring). `params`: None takes the set in use of the params file beside the craft
    file (when there is one); a text takes the set of that name; a mapping gives the values and
    reads no file; an empty mapping gives the values written in the craft file. A craft file is
    a Python file: a path whose name (resolved) does not end with `.py` is refused for each form
    of `params`."""
    site, owner = caller_site(), "hs.load"
    if not isinstance(path, str | os.PathLike) or not os.fspath(path):
        raise refused(owner, f"path={path!r} is not a path", site, field="path")
    file = Path(os.fspath(path)).expanduser().resolve()
    if not file.is_file():
        raise refused(owner, f"there is no file at {os.fspath(path)!r} ({file})", site,
                      field="path", path=os.fspath(path), file=str(file))
    if file.suffix != ".py":
        raise refused(owner, f"{os.fspath(path)!r} ({file}) is not a craft file: a craft file is "
                      "a Python file: its name ends with .py", site, field="path",
                      path=os.fspath(path), file=str(file))
    values, set_name, source = _values(params, file, site)
    module, code = _compiled(file)
    with _module_while_running(module):
        return _loaded(file, module, code, Params(values, source=source), set_name)


def _loaded(file: Path, module: types.ModuleType, code: types.CodeType, p: Params,
            set_name: str | None) -> Loaded:
    """Run the module code, call `craft(p)` and `solve(p)`, check what they give and that each
    value from outside was asked for."""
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
    unasked = p.unasked()
    if unasked:
        asked = [each.name for each in p.records]
        near = [nearest(name, asked) for name in unasked]
        shown = ", ".join(f"{name!r}" + ("" if hint is None else f" (did you mean {hint!r}?)")
                          for name, hint in zip(unasked, near, strict=True))
        known = ", ".join(repr(name) for name in asked) if asked else "none"
        raise UnknownKeys(
            f"craft file {file}: {p.source} names the parameter(s) {shown} that craft(p) and "
            f"solve(p) do not ask; the parameters of the craft file are {known}",
            data={"owner": "hs.load", "file": str(file), "field": "params",
                  "unknown": list(unasked), "nearest": near, "known": asked,
                  "source": p.source})
    return Loaded(craft, solve, p.records, file, set_name)


def _values(params: object, file: Path, site: str) -> tuple[dict[str, float], str | None, str]:
    """The values from outside the craft file `file` that `params` gives (module docstring), the
    name of their set (None: no set) and a text of where they come from."""
    if isinstance(params, Mapping):  # a mapping reads no params file; empty: the written values
        mapping = cast(Mapping[object, object], params)
        return checked_values(mapping, f"hs.load of the craft file {file}", "params"), None, \
            "params= of hs.load"
    if params is not None and not isinstance(params, str):
        raise refused("hs.load", f"params={params!r} is a {type(params).__name__}; give None (the "
                      "set in use of the params file), the name of a set, or a mapping of "
                      "parameter names to numbers", site, field="params", file=str(file))
    where = params_path(file)
    sets = read_params(file)
    if params is None:
        if sets is None or sets.use is None:
            return {}, None, "the craft file"
        name = sets.use
    elif sets is None:
        raise refused("hs.load", f"params={params!r} names a set, and there is no params file "
                      f"{where} beside the craft file {file}; write one with hs.write_params, or "
                      "give a mapping of values", site, field="params", file=str(file),
                      params_file=str(where))
    elif params not in sets.sets:
        names = list(sets.sets)
        listed = ", ".join(repr(each) for each in names) if names else "none"
        raise UnknownKeys(
            f"hs.load: params={params!r} is not a set of the params file {where} of the craft "
            f"file {file}; the sets are {listed}, declared at {site}",
            data={"owner": "hs.load", "file": str(file), "params_file": str(where),
                  "field": "params", "unknown": [params], "known": names,
                  "nearest": [nearest(params, names)], "site": site})
    else:
        name = params
    return dict(sets.sets[name]), name, f"the set {name!r} of the params file {where}"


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
    """`function(p)`; an error with the line of the craft file and, when `p` has values from
    outside the file, where they come from (`Params.source`)."""
    try:
        return function(p)
    except Exception as error:
        raise _located(error, file, p.source if p._values else None) from error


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


def _located(error: Exception, file: Path, source: str | None = None) -> HsError:
    """`error` with the path and the line of the craft file in its message and its data; with
    `source`, also where the values from outside come from (not for an error that names its
    source already: a value outside its range)."""
    if isinstance(error, HsError) and "source" in error.data:
        source = None
    line = _line_of(error, file)
    where = f"craft file {file}" + ("" if line is None else f", line {line}")
    extra: dict[str, object] = {}
    if source is not None:
        where += f" (with the values of {source})"
        extra["source"] = source
    if isinstance(error, HsError):
        data = {**error.data, "file": str(file), "line": line, **extra}
        try:
            return type(error)(f"{where}: {error.message}", data=data)
        except TypeError:  # a class with another constructor: the error as it is, in one class
            return InvalidDefinition(f"{where}: {error.message}",
                                     data={**data, "error": error.kind})
    text = error.msg if isinstance(error, SyntaxError) else str(error)
    return InvalidDefinition(f"{where}: {type(error).__name__}: {text}",
                             data={"file": str(file), "line": line,
                                   "error": type(error).__name__, **extra})


def _refused(file: Path, problem: str, **data: object) -> InvalidDefinition:
    return InvalidDefinition(f"craft file {file}: {problem}",
                             data={"owner": "hs.load", "file": str(file), **data})
