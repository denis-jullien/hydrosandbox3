"""A reference of a craft: an outside file (STEP, STL or Rhino) to measure the built parts
against (design 7.3).

`hs.Reference(path, placement=hs.Placement(), *, measure=True, match=None, deflection_m=None)`:

- `path`: the path of the file. A relative path is from the folder of the Python file that makes
  the reference (so a craft file can write `"assets/model.stp"`), as for `hs.FoilFile`; a call
  with no file (an interactive line) takes the current folder (`hydrosandbox._site`,
  `absolute_path`). The document holds the path as it is written.
- `placement`: where the file is (`hs.Placement`): its unit, its axes against the axes of the
  craft file, and the place `at_m` of its origin in the axes of the craft file (ruling X11 of
  stage 3). The default is a file in metres, in the axes of the craft file, with its origin at
  the origin of the craft file.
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

The reference reads the file one time, when it is made: `sha256` is the SHA-256 of its bytes
(64 hex digits), read in blocks. `located` is where the bytes were read (an absolute path), as
`located` of a `.foil` source. A reference of a document gets `sha256` from the document and
reads no file: `hs.Project.load` sets its `located` from the folder of the craft file
(`files_from`); with no folder (`hs.from_document` alone) it is empty and its `file` is `path`
from the current folder. The
reader of the triangles (`hs.reference.read`) refuses a file whose bytes have another SHA-256:
the file changed after the reference was made. The size limits of a STEP and a Rhino file are
in their readers (`hs.reference.read`), not here: a reference reads the bytes for the hash only.

A craft in axes other than the body axes turns the placement of each reference to a placement
against the body axes (`turned`, `hs.Placement.turned`). The reference of the craft and its
placement have the mark of the turn after their sites (`hydrosandbox.axes.TURNED_MARK`). Out of
a craft (a list of references given to `hs.reference.distances`, or to `hs.reference.read`) the
placement is read against the body axes (`hydrosandbox.placement`).
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from hydrosandbox._checks import check_positive, check_type, refused
from hydrosandbox._site import absolute_path, caller_folder, caller_site
from hydrosandbox.axes import Axes
from hydrosandbox.placement import Placement

__all__ = ["Reference", "hashed_file"]

_SHA256 = re.compile(r"[0-9a-f]{64}")

type Match = tuple[tuple[str, tuple[str, ...]], ...]

_AT_ORIGIN = Placement(declared_at="hs.Reference")
"""The default placement of `hs.Reference`: a file in metres, in the axes of the craft file, at
its origin. A reference that takes it gets an equal placement with the site of the reference."""


@dataclass(frozen=True, init=False)
class Reference:
    """A reference file of a craft (module docstring).

    `sha256` is empty when a person makes the reference: the reference reads the file. A
    document gives it. `located` is where the bytes were read (an absolute path); for a
    reference of a document, the path from the folder that `hs.Project.load` gives
    (`files_from`), else empty (the path from the current folder). `located` and `declared_at`
    are not in equality, in a document or in an id.
    """

    path: str
    placement: Placement
    measure: bool
    match: Match
    deflection_m: float | None
    sha256: str
    located: str = field(compare=False, repr=False)
    declared_at: str = field(compare=False, repr=False)

    def __init__(
        self,
        path: str | os.PathLike[str],
        placement: Placement = _AT_ORIGIN,
        *,
        measure: bool = True,
        match: Mapping[str, Sequence[str]] | Sequence[tuple[str, Sequence[str]]] | None = None,
        deflection_m: float | None = None,
        sha256: str = "",
        located: str = "",
        declared_at: str | None = None,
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
        if placement is _AT_ORIGIN:
            placement = Placement(declared_at=site)
        check_type(owner, "placement", placement, Placement, site)
        if not isinstance(measure, bool):
            raise refused(owner, f"measure={measure!r} must be True or False", site,
                          field="measure")
        pairs = _match(owner, match, site)
        deflection = (None if deflection_m is None
                      else check_positive(owner, "deflection_m", deflection_m, site))
        sha256, located = hashed_file(owner, "reference", written, sha256, located,
                                      caller_folder(), site)
        for name, value in (("path", written), ("placement", placement), ("measure", measure),
                            ("match", pairs), ("deflection_m", deflection), ("sha256", sha256),
                            ("located", located), ("declared_at", site)):
            object.__setattr__(self, name, value)

    @property
    def name(self) -> str:
        """The name of the reference: the stem of its path."""
        return Path(self.path).stem

    @property
    def file(self) -> Path:
        """The file to read: where the bytes were read, else `path` from the current folder."""
        return Path(self.located or self.path)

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
        """This reference written in a craft file in the axes `axes`: its placement against the
        body axes (`Placement.turned`, which composes the axes and refuses a second turn), with
        the site `site` (the caller marks it)."""
        return replace(self, placement=self.placement.turned(axes), declared_at=site)


def hashed_file(owner: str, what: str, written: str, sha256: str, located: str,
                folder: str | None, site: str) -> tuple[str, str]:
    """The SHA-256 and the absolute path of the outside file `written` (a path from `folder`) of
    `owner`, a `what` of a craft file. An empty `sha256`: the file is read. A `sha256` of a
    document: it is checked, no file is read and `located` stays."""
    if not isinstance(located, str):
        raise refused(owner, f"located={located!r} is not a path", site, field="located")
    if sha256 == "":
        located = located or absolute_path(written, folder)
        if not Path(located).is_file():
            raise refused(owner, f"there is no file at {written!r} ({located}): put the "
                          f"file at that path, or remove the {what} from the craft file",
                          site, field="path", path=written, located=located)
        with open(located, "rb") as handle:
            sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
    elif not isinstance(sha256, str) or _SHA256.fullmatch(sha256) is None:
        raise refused(owner, f"sha256={sha256!r} is not 64 hex digits", site, field="sha256")
    return sha256, located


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

