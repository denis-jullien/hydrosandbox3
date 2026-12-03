"""Importers: readers of source files of a craft. Each gives values in the axes of its file.

- `hydrosandbox.importers.gomboc`: Gomboc `.foil` files (numpy only).
- `hydrosandbox.importers.foil_file`: the spline kind of shape, a part made from the laws of a
  `.foil` file (`hs.FoilFile`). Importing it registers the shape source kind `"foil_file"`.

`import hydrosandbox` imports this package and its modules: `hs.importers.gomboc.read_foil`.
"""

from hydrosandbox.importers import foil_file, gomboc

__all__ = ["foil_file", "gomboc"]
