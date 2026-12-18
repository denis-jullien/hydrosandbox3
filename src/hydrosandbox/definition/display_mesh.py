"""A display mesh of a craft: a `.glb` file that the web desk shows (design D6, 7.5).

`hs.DisplayMesh(file, placement, frame="body")`:

- `file`: the path of a `.glb` file. A relative path is from the folder of the Python file that
  makes the record (as `hs.Reference`). The file must exist.
- `placement`: where the file is (`hs.Placement`): its unit, its axes and the place of its
  origin, against the axes of the craft file.
- `frame`: the name of a joint or a mount of the craft, or `"body"`. The placement is against
  the axes of this frame.

The core never reads the file. The record is for the desk only: it is not in the document of the
craft, so it is in no id of `Craft.ids` and no physics reads it. A craft in axes other than the
body axes turns the placement of each mesh to a placement against the body axes
(`DisplayMesh.turned`).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from hydrosandbox._checks import check_type, refused
from hydrosandbox._site import absolute_path, caller_folder, caller_site
from hydrosandbox.axes import Axes
from hydrosandbox.placement import Placement

__all__ = ["DisplayMesh"]

_AT_ORIGIN = Placement(declared_at="hs.DisplayMesh")


@dataclass(frozen=True, init=False)
class DisplayMesh:
    """A display mesh of a craft (module docstring). `located` is the absolute path of the
    file. `located` and `declared_at` are not in equality."""

    file: str
    placement: Placement
    frame: str
    located: str = field(compare=False, repr=False)
    declared_at: str = field(compare=False, repr=False)

    def __init__(
        self,
        file: str | os.PathLike[str],
        placement: Placement = _AT_ORIGIN,
        frame: str = "body",
        *,
        located: str = "",
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        owner = "hs.DisplayMesh"
        if not isinstance(file, str | os.PathLike) or not os.fspath(file):
            raise refused(owner, f"file={file!r} is not a path", site, field="file")
        written = os.fspath(file)
        if not written.lower().endswith(".glb"):
            raise refused(owner, f"file={written!r} must end with .glb", site, field="file")
        if placement is _AT_ORIGIN:
            placement = Placement(declared_at=site)
        check_type(owner, "placement", placement, Placement, site)
        if not isinstance(frame, str) or not frame:
            raise refused(owner, f"frame={frame!r} must be a frame name or 'body'", site,
                          field="frame")
        if not located:
            located = absolute_path(written, caller_folder())
        if not Path(located).is_file():
            raise refused(owner, f"there is no file at {written!r} ({located}): put the file "
                          "at that path, or remove the display mesh", site, field="file",
                          path=written, located=located)
        for name, value in (("file", written), ("placement", placement), ("frame", frame),
                            ("located", located), ("declared_at", site)):
            object.__setattr__(self, name, value)

    def turned(self, axes: Axes, site: str) -> DisplayMesh:
        """This mesh written in a craft file in the axes `axes`: its placement against the body
        axes (`Placement.turned`), with the site `site`."""
        return replace(self, placement=self.placement.turned(axes), declared_at=site)
