"""PNG pictures of an exported mesh, made by ParaView (`pvpython`) off screen.

The ParaView script is the string `_SCRIPT`. Only `pvpython` runs it, so this package does not
import `paraview`. The script gets the folder and a JSON request (picture size, views) as
arguments.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType

from hydrosandbox._site import caller_site
from hydrosandbox.definition._checks import _refused  # pyright: ignore[reportPrivateUsage]

WIDTH_PX, HEIGHT_PX = 1600, 1000
"""The size of each picture."""

type _Vec3 = tuple[float, float, float]

VIEWS: Mapping[str, tuple[_Vec3, _Vec3, str]] = MappingProxyType(
    {
        "iso": ((1.0, -1.0, 0.8), (0.0, 0.0, 1.0), "iso: from ahead, starboard and above"),
        "top": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), "top: from above, bow to the right, port up"),
        "side": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), "side: from starboard, bow to the right"),
        "front": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), "front: from ahead, port to the right"),
    }
)
"""For each view, in display axes (x forward, y port, z up): the direction from the mesh to the
camera, the direction that is up in the picture, and the title."""

_TIMEOUT_S = 120.0
"""The longest time that `pvpython` can run."""

_SCRIPT = r"""
import json
import sys
from pathlib import Path

from paraview import servermanager
from paraview import simple as pv

MARGIN = 1.3  # free space around the mesh, so that the axes and the colour bar do not hide it
COLOURS = [
    (0.75, 0.75, 0.75),
    (0.89, 0.29, 0.20),
    (0.20, 0.45, 0.85),
    (0.25, 0.65, 0.30),
    (0.90, 0.60, 0.10),
    (0.55, 0.30, 0.75),
]
SHOWN = ("lattice_", "loft_", "collocation_")


def unit(v):
    size = sum(c * c for c in v) ** 0.5
    return [c / size for c in v]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def main(folder, request):
    px_w, px_h = request["size_px"]
    views = request["views"]
    files = json.loads((folder / "index.json").read_text())["files"]
    readers = {}
    points = []
    for name in files:
        if name.startswith(SHOWN):
            reader = pv.XMLPolyDataReader(FileName=[str(folder / name)])
            reader.UpdatePipeline()
            data = servermanager.Fetch(reader)
            points += [data.GetPoint(k) for k in range(data.GetNumberOfPoints())]
            readers[name] = reader
    if not points:
        sys.exit(f"no lattice, loft or collocation point in {folder / 'index.json'}")
    size = max(max(p[k] for p in points) - min(p[k] for p in points) for k in range(3))

    view = pv.CreateView("RenderView")
    view.ViewSize = [px_w, px_h]
    view.UseColorPaletteForBackground = 0
    view.Background = [1.0, 1.0, 1.0]
    view.OrientationAxesVisibility = 1
    view.CameraParallelProjection = 1

    flaps = 0
    lut = pv.GetColorTransferFunction("flap")
    for name, reader in readers.items():
        shown = pv.Show(reader, view)
        if name.startswith("lattice_"):
            shown.SetRepresentationType("Surface With Edges")
            shown.EdgeColor = [0.1, 0.1, 0.1]
            shown.LineWidth = 1.5
            shown.Ambient = 0.35
            pv.ColorBy(shown, ("CELLS", "flap"))
            flaps = max(flaps, int(reader.CellData["flap"].GetRange()[1]) + 1)
        elif name.startswith("loft_"):
            shown.SetRepresentationType("Surface")
            shown.AmbientColor = shown.DiffuseColor = [0.55, 0.65, 0.80]
            shown.Opacity = 0.2
        else:
            shown.SetRepresentationType("Points")
            shown.AmbientColor = shown.DiffuseColor = [0.0, 0.0, 0.0]
            shown.PointSize = 4.0
            shown.RenderPointsAsSpheres = 1
            arrows = pv.Glyph(Input=reader, GlyphType="Arrow")
            arrows.OrientationArray = ["POINTS", "normal"]
            arrows.ScaleArray = ["POINTS", "No scale array"]
            arrows.ScaleFactor = 0.035 * size
            arrows.GlyphMode = "All Points"
            glyphs = pv.Show(arrows, view)
            glyphs.ColorArrayName = ["POINTS", ""]
            glyphs.AmbientColor = glyphs.DiffuseColor = [0.1, 0.55, 0.2]

    lut.InterpretValuesAsCategories = 1
    annotations, colours = ["-1", "fixed"], list(COLOURS[0])
    for k in range(flaps):
        annotations += [str(k), f"flap {k}"]
        colours += list(COLOURS[1 + k % (len(COLOURS) - 1)])
    lut.Annotations = annotations
    lut.IndexedColors = colours
    bar = pv.GetScalarBar(lut, view)
    bar.Title = "flap"
    bar.ComponentTitle = ""
    bar.TitleColor = bar.LabelColor = [0.0, 0.0, 0.0]
    bar.Visibility = 1

    text = pv.Text(Text="")
    label = pv.Show(text, view)
    label.Color = [0.0, 0.0, 0.0]
    label.FontSize = 20
    label.WindowLocation = "Upper Center"

    for name, direction, up, title in views:
        d = unit(direction)
        u = unit([up[k] - dot(up, d) * d[k] for k in range(3)])
        r = cross(u, d)
        across = [dot(p, r) for p in points]
        along = [dot(p, u) for p in points]
        middle_r = 0.5 * (min(across) + max(across))
        middle_u = 0.5 * (min(along) + max(along))
        width, height = max(across) - min(across), max(along) - min(along)
        depth = dot(points[0], d)
        focal = [middle_r * r[k] + middle_u * u[k] + depth * d[k] for k in range(3)]
        text.Text = title + "  (display axes: x forward, y port, z up; arrows: normals)"
        view.CameraFocalPoint = focal
        view.CameraPosition = [focal[k] + 4.0 * size * d[k] for k in range(3)]
        view.CameraViewUp = u
        view.CameraParallelScale = MARGIN * max(0.5 * height, 0.5 * width * px_h / px_w)
        pv.SaveScreenshot(str(folder / f"mesh_{name}.png"), view, ImageResolution=[px_w, px_h])


main(Path(sys.argv[1]), json.loads(sys.argv[2]))
"""


def pictures(
    folder: str | Path, *, views: Sequence[str] = ("iso", "top", "side", "front")
) -> list[Path]:
    """Write one PNG for each view of the mesh that `hs.export.paraview` wrote into `folder`.

    The files are `mesh_<view>.png`, 1600 x 1000 pixels, in `folder`. Each shows the lattices
    as surfaces with their edges, coloured by `flap`; the lofts as transparent surfaces; the
    collocation points as dots, with an arrow along each normal. The camera is parallel. In
    display axes (x forward, y port, z up):

    - `iso`: from ahead, starboard and above, along (1, -1, 0.8); z up in the picture.
    - `top`: from above, along +z; the bow to the right, port up.
    - `side`: from starboard, along -y; the bow to the right, z up.
    - `front`: from ahead, along +x; port to the right, z up.

    `pvpython` runs off screen. Raise `InvalidDefinition` when `pvpython` is not on the path,
    when it fails (with its standard error), when it runs longer than 120 s, or when a picture
    is not written. Return the paths in the order of `views`.
    """
    site = caller_site()
    owner = "pictures"
    out = Path(folder).resolve()
    if isinstance(views, str):
        raise _refused(
            owner, f"views={views!r} is a str, give a sequence of names", site, field="views"
        )
    names = list(views)
    for name in names:
        if name not in VIEWS:
            raise _refused(
                owner,
                f"unknown view {name!r}, give one of {', '.join(VIEWS)}",
                site,
                field="views",
                unknown=name,
                known=list(VIEWS),
            )
    if len(set(names)) != len(names):
        raise _refused(owner, f"views={names} has a name two times", site, field="views")
    if not (out / "index.json").is_file():
        raise _refused(
            owner,
            f"{out} has no index.json; write the mesh first with hs.export.paraview",
            site,
            field="folder",
        )
    pvpython = shutil.which("pvpython")
    if pvpython is None:
        raise _refused(
            owner,
            "pvpython is not on the PATH; install ParaView and put its bin folder on the PATH",
            site,
            field="pvpython",
        )

    request = {
        "size_px": [WIDTH_PX, HEIGHT_PX],
        "views": [[name, *VIEWS[name]] for name in names],
    }
    files = [out / f"mesh_{name}.png" for name in names]
    for path in files:
        path.unlink(missing_ok=True)
    command = [pvpython, "--force-offscreen-rendering", "-c", _SCRIPT, str(out)]
    command.append(json.dumps(request))
    try:
        run = subprocess.run(
            command, capture_output=True, text=True, timeout=_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        raise _refused(
            owner, f"pvpython ran longer than {_TIMEOUT_S:g} s", site, field="pvpython"
        ) from None
    if run.returncode != 0:
        raise _refused(
            owner,
            f"pvpython failed with exit code {run.returncode}:\n{run.stderr.strip()}",
            site,
            field="pvpython",
            returncode=run.returncode,
            stderr=run.stderr,
        )
    missing = [path.name for path in files if not path.is_file()]
    if missing:
        raise _refused(
            owner,
            f"pvpython did not write {', '.join(missing)}:\n{run.stderr.strip()}",
            site,
            field="pvpython",
            missing=missing,
        )
    return files
