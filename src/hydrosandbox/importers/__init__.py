"""Importers: readers of source files of a craft. Each gives values in the axes of its file.

- `hydrosandbox.importers.gomboc`: Gomboc `.foil` files (numpy only).

`import hydrosandbox` imports this package and its modules: `hs.importers.gomboc.read_foil`.
"""

from hydrosandbox.importers import gomboc

__all__ = ["gomboc"]
