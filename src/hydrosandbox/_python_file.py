"""How the package runs a Python file of the user: a craft file (`hs.load`) or a run file
(`hs.plant.load_run`).

- `compiled(file, prefix, what)`: the code of the file, compiled with its real path, and a module
  whose name is outside the package (`<prefix>_<stem>`). So the declaration site of each object is
  a line of the file.
- `module_while_running(module)`: the module is in `sys.modules` only while the file runs (a
  dataclass of the file needs it); after, `sys.modules` is as it was.
- `located(error, file, what, source)`: an error of the file with the path and the line of the
  file in its text and its data (`file`, `line`; None when no line of the file is in the
  traceback). An `HsError` keeps its class; another error becomes an `InvalidDefinition`.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from hydrosandbox.errors import HsError, InvalidDefinition

__all__ = ["compiled", "line_of", "located", "module_while_running"]


def compiled(file: Path, prefix: str, what: str) -> tuple[types.ModuleType, types.CodeType]:
    """The module of `file` (the name `<prefix>_<stem>`, outside the package) and its code,
    compiled with the real path of the file. An error that stops the compile (also a syntax
    error) comes back from `located` with `what` (for example `"craft file"`)."""
    try:
        code = compile(file.read_text(encoding="utf-8"), str(file), "exec", dont_inherit=True)
    except (OSError, SyntaxError, ValueError) as error:
        raise located(error, file, what) from error
    module = types.ModuleType(f"{prefix}_{file.stem}")
    module.__file__ = str(file)
    return module, code


@contextmanager
def module_while_running(module: types.ModuleType) -> Iterator[None]:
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


def line_of(error: BaseException, file: Path) -> int | None:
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


def located(error: Exception, file: Path, what: str, source: str | None = None) -> HsError:
    """`error` with `what`, the path and the line of `file` in its message and its data; with
    `source`, also where the values from outside come from (not for an error that names its
    source already: a value outside its range)."""
    if isinstance(error, HsError) and "source" in error.data:
        source = None
    line = line_of(error, file)
    where = f"{what} {file}" + ("" if line is None else f", line {line}")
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
