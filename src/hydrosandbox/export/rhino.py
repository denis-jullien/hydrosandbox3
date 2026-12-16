"""The built craft as a Rhino file (`.3dm`), for display in a CAD tool. No physics.

`write(craft, mesh, path, placement=...)` writes the craft at zero joint angles in the axes and
the unit of a CAD model placed by `placement` (`hs.Placement`), so that it lies on that model
when both are open in Rhino.

The placement, one rule. A placement with the mark of the turn (`hydrosandbox.axes.TURNED_MARK`:
a placement of `craft.references`, or a placement that `Placement.turned` made) is against the
body axes: the export uses it as it is. A placement with no mark is written against the axes of
the craft file (`hydrosandbox.placement`, ruling X11 of stage 3): for a craft in axes other than
the body axes the export turns it one time (`placement.turned(craft.axes)`); for a craft in body
axes it is against the body axes already. So `placement=craft.references[0].placement` and the
placement that the craft file writes for that reference give the same file.
The numbers that a person reads in Rhino are then in the axes of the CAD; the definition of the
craft keeps body axes (+x forward, +y starboard, +z down) and metres.

The file is an output. Nothing reads it back as a craft: the craft is what its definition says.

Layers and names (a person browses them in the layer panel of Rhino):

- `built`, the top layer. Under it one layer for each foil, strut and pod with the name of the
  part (`built::rudder_port`), in the order of the parts of the craft. It holds the loft as one
  mesh `<part> loft` (its quads as quads, its triangles as triangles); for a foil or a strut the
  outline of each station as a closed curve `<part> station <k>` (k from 1, in the order of the
  built sections); each named point of that part that the caller gives (a point object with
  the name of the point, as `rudder.first.le` of `hs.export.points`); for each flap its hinge line
  `<part> flap <n> hinge` (n from 1, in the order of the flaps of the foil); for each moving panel
  its pivot line `<part> panel <n> pivot` (n from 1, in the order of the panels of the foil).
- `built::<propeller>` for each propeller: a point `<propeller> centre`, a line
  `<propeller> axis` along its thrust direction with the length of its radius, and its disc as a
  closed curve `<propeller> disc` (a circle of `DISC_POINTS` points).
- `built::frames`: for each frame a point `<frame> pivot`; for a revolute joint also a line
  `<frame> axis` from the pivot along the axis, `AXIS_LINE_LENGTH_M` long. A frame with no
  joint or a fixed joint has its pivot only.

Each part and propeller layer has a colour of `LAYER_COLOURS`, in turn; `frames` is
`FRAMES_COLOUR`. The texts of the document: `shape_id`, `mechanism_id` and `propulsion_id` (the
ids of the layers of the craft that the file shows: the parts, the frames, the propellers;
`Craft.ids`, design 6.6), `axes` and `unit` in words, `made_by`; the caller adds or replaces
keys (`text`).
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._version import code_id
from hydrosandbox.axes import Axes, has_mark
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, LiftingPart
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.export.scene import scene
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.placement import Placement
from hydrosandbox.rhino import new_file

__all__ = ["AXIS_LINE_LENGTH_M", "DISC_POINTS", "FRAMES_COLOUR", "FRAMES_LAYER",
           "LAYER_COLOURS", "TOP_LAYER", "axes_text", "write"]

TOP_LAYER = "built"
"""The top layer of the file."""
FRAMES_LAYER = "frames"
"""The layer of the frames, under `TOP_LAYER`."""
LAYER_COLOURS = ((214, 39, 40), (31, 119, 180), (44, 160, 44), (255, 127, 14),
                 (148, 103, 189), (23, 190, 207))
"""The colours (RGB) of the layers of the parts and the propellers, in turn."""
FRAMES_COLOUR = (128, 128, 128)
"""The colour (RGB) of the layer `frames`."""
AXIS_LINE_LENGTH_M = 0.1
"""The drawn length of the axis line of a joint, so that its direction shows. For display."""
DISC_POINTS = 64
"""The points of the circle of a propeller disc. For display."""
SUFFIX = ".3dm"
"""The suffix of a Rhino file (in any case): Rhino chooses how to read a file by its suffix."""
AT_DECIMALS = 6
"""The decimals of `at_m` in `axes_text`: 1 micrometre."""
_AXIS_WORDS = (("forward", "aft"), ("starboard", "port"), ("down", "up"))
"""The words of the + and the - direction of body x, y and z."""


def write(craft: Craft, mesh: Mesh, path: str | Path, *, placement: Placement | None = None,
          points: Mapping[str, ArrayLike] | None = None,
          text: Mapping[str, str] | None = None) -> Path:
    """Write the built craft at `path` as a Rhino file and return the path (module docstring).

    `mesh` is a mesh of `craft` (`hs.mesh`, or `mesh_unchecked` when a gate fails). Each
    position goes from body axes to the axes of the file (`Placement.to_file`, by index and
    sign), then to the unit of the placement (`mm`, `m` or `inch`; the unit of the file). A
    `placement` with no mark of the turn is against the axes of the craft file: the export turns
    it by `craft.axes` one time; a placement with the mark is used as it is (module docstring).
    With no `placement`, the file is in body axes and metres. `points`: named
    points in body axes and metres, as
    `hs.export.points(craft)` gives them; `<part>.first.le` goes on the layer of `<part>`. With
    none, no named point is written. `text`: texts of the document to add or replace. A `path`
    that does not end with `.3dm` (in any case) is refused.
    """
    if Path(path).suffix.lower() != SUFFIX:
        raise InvalidDefinition(f"Rhino file {path}: a Rhino file ends with {SUFFIX}; give a "
                                f"path that ends with {SUFFIX}",
                                data={"argument": "path", "file": str(path)})
    if placement is not None and not isinstance(placement, Placement):
        raise InvalidDefinition(f"Rhino file {path}: placement is {type(placement).__name__}, "
                                "give hs.Placement or None",
                                data={"argument": "placement", "file": str(path)})
    placed_file = (placement if placement is None or has_mark(placement.declared_at)
                   or craft.axes == Axes.BODY else placement.turned(craft.axes))
    unit = "m" if placed_file is None else placed_file.unit
    out = new_file(unit)
    picture = scene(craft, mesh)
    lifting = {part.name: part for part in craft.lifting_parts()}
    owners = {part.name for part in picture.parts if part.kind != "pod"}
    placed: dict[str, list[tuple[str, NDArray[np.float64]]]] = {}
    for name, value in (points or {}).items():
        part = name.rsplit(".", 2)[0] if name.count(".") >= 2 else ""
        if part not in owners:
            raise InvalidDefinition(
                f"Rhino file: the point {name!r} does not name a point of a foil or a strut of "
                f"{craft.name!r} (<part>.first.le); its parts: {', '.join(sorted(owners))}",
                data={"argument": "points", "point": name})
        placed.setdefault(part, []).append((name, _point_m(name, value)))

    def to_file(points_body_m: ArrayLike) -> NDArray[np.float64]:
        """Points in body axes and metres to the axes and the unit of the file."""
        body_m = np.asarray(points_body_m, dtype=np.float64).reshape(-1, 3)
        if placed_file is None:
            return body_m
        return placed_file.to_file(body_m) / placed_file.unit_m

    out.layer((TOP_LAYER,))
    colours = itertools.cycle(LAYER_COLOURS)
    for part in picture.parts:
        layer = (TOP_LAYER, part.name)
        out.layer(layer, next(colours))
        out.add_mesh(to_file(part.loft_points), part.loft_tris, quads=part.loft_quads,
                     name=f"{part.name} loft", layer=layer)
        for k, outline in enumerate(part.outlines, start=1):
            out.add_curve(to_file(outline), name=f"{part.name} station {k}", layer=layer,
                          closed=True)
        for name, value in placed.get(part.name, []):
            out.add_point(to_file(value)[0], name=name, layer=layer)
        for k, flap in enumerate(part.flaps):
            a, b = to_file([flap.hinge_a, flap.hinge_b])
            out.add_line(a, b, name=_piece_name(lifting[part.name], k), layer=layer)
    for propeller in picture.propellers:
        layer = (TOP_LAYER, propeller.name)
        out.layer(layer, next(colours))
        radius_m = 0.5 * propeller.diameter_m
        centre_m, axis = propeller.centre_m, propeller.axis
        out.add_point(to_file(centre_m)[0], name=f"{propeller.name} centre", layer=layer)
        a, b = to_file([centre_m, centre_m + radius_m * axis])
        out.add_line(a, b, name=f"{propeller.name} axis", layer=layer)
        out.add_curve(to_file(_circle_m(centre_m, axis, radius_m)),
                      name=f"{propeller.name} disc", layer=layer, closed=True)
    layer = (TOP_LAYER, FRAMES_LAYER)
    out.layer(layer, FRAMES_COLOUR)
    for frame in picture.frames:
        out.add_point(to_file(frame.pivot)[0], name=f"{frame.name} pivot", layer=layer)
        if frame.kind == "joint" and frame.axis is not None:
            a, b = to_file([frame.pivot, frame.pivot + AXIS_LINE_LENGTH_M * frame.axis])
            out.add_line(a, b, name=f"{frame.name} axis", layer=layer)
    ids = craft.ids
    texts = {"shape_id": ids.shape, "mechanism_id": ids.mechanism,
             "propulsion_id": ids.propulsion, "axes": axes_text(placed_file), "unit": unit,
             "made_by": f"hydrosandbox {code_id()}", **(text or {})}
    for key, value in texts.items():
        out.set_text(key, value)
    return out.write(path)


def axes_text(placement: Placement | None) -> str:
    """The axes of a file in words, as the text `axes` of the document gives them: the body
    direction of each file axis, and the origin of the file as a body point in metres (the
    `at_m` of `placement`), with `AT_DECIMALS`. `placement` is read against the body axes (a
    placement that a craft turned, or a placement of a craft in body axes)."""
    if placement is None:
        return "body axes: x forward, y starboard, z down"
    words = tuple(placement.axes)
    directions = []
    for letter in "xyz":
        body = next(k for k, word in enumerate(words) if word[1] == letter)
        directions.append(f"{letter} {_AXIS_WORDS[body][words[body][0] == '-']}")
    at = ", ".join(_number(value, AT_DECIMALS) for value in placement.at_m)
    return f"file {', '.join(directions)}; file origin at body ({at}) m"


def _piece_name(part: LiftingPart, k: int) -> str:
    """The name of the line of the piece `k` of `PartScene.flaps` of `part`: the hinge line of a
    flap, then the pivot line of a moving panel (module docstring)."""
    flaps = part.flaps if isinstance(part, Foil) else ()
    if k < len(flaps):
        return f"{part.name} flap {k + 1} hinge"
    return f"{part.name} panel {k - len(flaps) + 1} pivot"


def _number(value: float, decimals: int) -> str:
    """`value` with `decimals` decimals, with no zeros at the end and no -0."""
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _point_m(name: str, value: object) -> NDArray[np.float64]:
    """The named point `value` as 3 finite numbers, or `InvalidDefinition` that names it."""
    try:
        point = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        point = np.empty(0)
    if point.shape != (3,) or not np.isfinite(point).all():
        raise InvalidDefinition(f"Rhino file: the point {name!r} must be 3 finite numbers (body "
                                f"axes, metres); got {value!r}",
                                data={"argument": "points", "point": name})
    return point


def _circle_m(centre_m: NDArray[np.float64], axis: NDArray[np.float64],
              radius_m: float) -> NDArray[np.float64]:
    """`DISC_POINTS` points of the circle of `radius_m` about `centre_m`, across the unit
    `axis`, in body axes and metres."""
    other = np.eye(3)[int(np.argmin(np.abs(axis)))]  # the body axis farthest from `axis`
    first = np.cross(axis, other)
    first /= np.linalg.norm(first)
    second = np.cross(axis, first)
    turns = np.linspace(0.0, 2.0 * np.pi, DISC_POINTS, endpoint=False)
    return centre_m + radius_m * (np.outer(np.cos(turns), first)
                                  + np.outer(np.sin(turns), second))
