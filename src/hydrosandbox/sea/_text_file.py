"""The text of a sea file, its lines and its numbers: one rule for the three readers.

The readers are `table_file` (`Sea.read`), `climate` (`Climate.read`) and `record_files`
(`read_csv`, `read_puertos`). Each reader keeps its own rule for `nan` and `inf`.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from hydrosandbox._checks import refused
from hydrosandbox._site import absolute_path, caller_folder

# A decimal number in ASCII: a sign, digits with one point, and an exponent. `float()` also takes
# "1_0" (10), digits of other scripts, "nan" and "inf": this pattern does not.
_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)
_INFINITY = re.compile(r"[+-]?inf(?:inity)?", re.IGNORECASE)


def located(
    path: str | os.PathLike[str], owner: str, site: str, *, must_exist: bool = True
) -> Path:
    """The absolute path of a sea file. A relative path is read from the folder of the calling
    file (the first frame outside the package, `_site.caller_folder`), or from the current folder
    when the caller has no file (an interactive line, `exec` of a text). This is the rule of
    `hs.FoilFile` and `hs.Reference` (`_site.absolute_path`); decision of Denis 2026-12-12.

    With `must_exist`, a path with no file is refused with the path as given and as resolved.
    The result is resolved (a link gives its target): take the name for a message or a note
    from the path as the user wrote it.
    """
    if not isinstance(path, str | os.PathLike) or not os.fspath(path):
        raise refused(owner, f"path={path!r} is not a path", site, field="path")
    written = os.fspath(path)
    found = Path(absolute_path(written, caller_folder()))
    if must_exist and not found.is_file():
        raise refused(
            owner, f"there is no file at {written!r} ({found})", site, path=written,
            located=str(found),
        )
    return found


def read_text(path: str | Path) -> str:
    """The text of the file as UTF-8, or as latin-1 when UTF-8 fails (a Spanish text file).

    A BOM at the start is dropped.
    """
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def file_lines(text: str) -> list[str]:
    """The lines of `text`, split on "\\n" only, with a "\\r" at the end of a line dropped.

    So item n - 1 is line n of the file. `str.splitlines()` also splits on other characters
    (for example "\\x0c" and "\\u2028"), and then the line numbers are wrong.
    """
    return [line.removesuffix("\r") for line in text.split("\n")]


def parse_number(text: str, *, infinity: bool = False) -> float:
    """The number of a cell. ValueError when the cell is not a plain decimal number.

    `nan` is always refused. `inf` (or `+inf`, `-inf`, `infinity`) is refused unless
    `infinity=True`.
    """
    cell = text.strip()
    if _NUMBER.fullmatch(cell) or (infinity and _INFINITY.fullmatch(cell)):
        return float(cell)
    raise ValueError(text)


def data_rows(
    path: str | Path, header: str, count: int, owner: str, site: str, *, name: str
) -> list[tuple[str, list[str]]]:
    """The data rows of a CSV file that has one exact header line.

    The lines that start with `#` and the empty lines are skipped. Each item is the place
    (`<name> line <n>`) and the `count` fields of the row. The file must have the header line,
    and each row must have `count` fields. `name` is the file name as the user wrote it (not
    the name of a link target), for the messages.
    """
    rows: list[tuple[str, list[str]]] = []
    header_seen = False
    for line_number, raw in enumerate(file_lines(read_text(path)), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        place = f"{name} line {line_number}"
        if not header_seen:
            if line != header:
                raise refused(
                    owner, f"{place}: the header must be exactly '{header}', not '{line}'", site
                )
            header_seen = True
            continue
        fields = line.split(",")
        if len(fields) != count:
            raise refused(owner, f"{place}: expected {count} fields, found {len(fields)}", site)
        rows.append((place, fields))
    if not header_seen:
        raise refused(owner, f"{name} has no header line '{header}'", site)
    return rows
