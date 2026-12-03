"""A reference of a craft: an outside file (STEP, STL or Rhino) to measure the built parts
against (design 7.3).

`hs.Reference(path, placement, *, measure=True, match=None, deflection_m=None)`:

- `path`: the path of the file. A relative path is from the folder of the Python file that makes
  the reference (so a craft file can write `"assets/model.stp"`), as for `hs.FoilFile`; a call
  with no file (an interactive line) takes the current folder. The document holds the path as it
  is written.
- `placement`: where the file is (`hs.Placement`): its axes, its unit and the place of its
  origin in the axes of the craft file.
- `measure`: the built parts are measured against this reference.
- `match`: for a part (its name), the names of the groups of the file that it is measured
  against (`#2`, `#3` for a second and a third group of one name,
  `hydrosandbox.reference.names.numbered`). An empty list: the part is not measured against
  this reference. On a craft, a part that `match` does not name is measured against each group
  whose name is the name of an element of the part (design 7.3), else against all groups
  (`hydrosandbox.reference.distances`). It is kept as a tuple of `(part, groups)` pairs, in the
  order given.
- `deflection_m`: the largest distance of the triangles of a CAD file from its surface, in
  metres; None: the reader chooses it from the size of the model.

The name of a reference is the stem of its path (`model.stp` gives `model`). Two references of
one craft cannot have one name.

The reference reads the bytes of the file one time, when it is made: `sha256` is their SHA-256
(64 hex digits). A reference of a document gets `sha256` from the document and does not read the
file. The reader of the triangles (`hs.reference.read`) refuses a file whose bytes have another
SHA-256: the file changed after the reference was made.

A craft in other axes turns the placement of each reference (`turned`): the reference of the
craft has `at_m` in body axes and the mark of the turn after its site
(`hydrosandbox.definition.axes.TURNED_MARK`).
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from hydrosandbox._checks import check_positive, check_type, refused
from hydrosandbox._site import caller_file, caller_site
from hydrosandbox.axes import Axes
from hydrosandbox.placement import Placement

__all__ = ["Reference"]

_SHA256 = re.compile(r"[0-9a-f]{64}")

type Match = tuple[tuple[str, tuple[str, ...]], ...]


@dataclass(frozen=True, init=False)
class Reference:
    """A reference file of a craft (module docstring).

    `sha256` is empty when a person makes the reference: the reference reads the file. A
    document gives it. `_located` is where the bytes were read (an absolute path); empty for a
    reference of a document (the path from the current folder). Not in equality, in a document
    or in an id.
    """

    path: str
    placement: Placement
    measure: bool
    match: Match
    deflection_m: float | None
    sha256: str
    _located: str = field(compare=False, repr=False)
    declared_at: str = field(compare=False, repr=False)

    def __init__(
        self,
        path: str | os.PathLike[str],
        placement: Placement,
        *,
        measure: bool = True,
        match: Mapping[str, Sequence[str]] | Sequence[tuple[str, Sequence[str]]] | None = None,
        deflection_m: float | None = None,
        sha256: str = "",
        declared_at: str | None = None,
        _located: str = "",
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        owner = "hs.Reference"
        if not isinstance(path, str | os.PathLike) or not os.fspath(path):
            raise refused(owner, f"path={path!r} is not a path", site, field="path")
        written = os.fspath(path)
        stem = Path(written).stem
        owner = f"reference {stem!r}"
        if not stem or "." in stem:
            raise refused(owner, f"the stem of the path {written!r} is the name of the "
                          "reference: it must not be empty and must not contain '.'", site,
                          field="path")
        check_type(owner, "placement", placement, Placement, site)
        if not isinstance(measure, bool):
            raise refused(owner, f"measure={measure!r} must be True or False", site,
                          field="measure")
        pairs = _match(owner, match, site)
        deflection = (None if deflection_m is None
                      else check_positive(owner, "deflection_m", deflection_m, site))
        located = _located
        if sha256 == "":
            located = located or _resolved(written, _folder_of(caller_file()))
            if not Path(located).is_file():
                raise refused(owner, f"there is no file at {written!r} ({located})", site,
                              field="path", path=written, located=located)
            sha256 = hashlib.sha256(Path(located).read_bytes()).hexdigest()
        elif not isinstance(sha256, str) or _SHA256.fullmatch(sha256) is None:
            raise refused(owner, f"sha256={sha256!r} is not 64 hex digits", site,
                          field="sha256")
        for name, value in (("path", written), ("placement", placement), ("measure", measure),
                            ("match", pairs), ("deflection_m", deflection), ("sha256", sha256),
                            ("_located", located), ("declared_at", site)):
            object.__setattr__(self, name, value)

    @property
    def name(self) -> str:
        """The name of the reference: the stem of its path."""
        return Path(self.path).stem

    @property
    def file(self) -> Path:
        """The file to read: where the bytes were read, else `path` from the current folder."""
        return Path(self._located or self.path)

    @property
    def unit(self) -> str:
        """The unit of the file (`placement.unit`)."""
        return self.placement.unit

    def groups_of(self, part: str) -> tuple[str, ...] | None:
        """The groups of `match` for the part `part`; None when `match` does not name it."""
        for name, groups in self.match:
            if name == part:
                return groups
        return None

    def turned(self, axes: Axes, site: str) -> Reference:
        """This reference written in a craft file in the axes `axes`: its placement turned to
        body axes (`Placement.turned`), with the site `site` (the caller marks it)."""
        return replace(self, placement=self.placement.turned(axes, declared_at=site),
                       declared_at=site)


def _match(owner: str, given: object, site: str) -> Match:
    """`match` as a tuple of `(part, groups)` pairs: from None, a mapping, or pairs."""
    if given is None:
        return ()
    if isinstance(given, Mapping):
        items: Iterable[object] = given.items()  # pyright: ignore[reportUnknownMemberType]
    elif isinstance(given, list | tuple):
        items = given
    else:
        raise refused(owner, f"match is {type(given).__name__}, give a mapping from a part name "
                      "to a list of group names", site, field="match")
    out: list[tuple[str, tuple[str, ...]]] = []
    for item in items:
        pair = tuple(item) if isinstance(item, list | tuple) else ()
        part, groups = pair if len(pair) == 2 else (None, None)
        if (not isinstance(part, str) or not part or isinstance(groups, str)
                or not isinstance(groups, list | tuple)
                or not all(isinstance(group, str) and group for group in groups)):
            raise refused(owner, f"match item {item!r}: give a part name and a list of group "
                          "names", site, field="match")
        if any(part == known for known, _ in out):
            raise refused(owner, f"match names the part {part!r} two times", site,
                          field="match")
        out.append((part, tuple(groups)))
    return tuple(out)


def _resolved(path: str, folder: str | None) -> str:
    """`path` as an absolute path: a relative path is from `folder` (else from the current
    folder)."""
    given = Path(path).expanduser()
    if not given.is_absolute() and folder is not None:
        given = Path(folder) / given
    return str(given.resolve())


def _folder_of(file: str | None) -> str | None:
    return None if file is None else str(Path(file).resolve().parent)
