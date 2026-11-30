"""Craft files: the loader that reads a craft from YAML and CSV files that a person edits.

- `load(path, texts=None, store=None, costly="compute")`: the craft of a top file, as a
  `Craft` with the vessel of the core (`hydrosandbox.craft.build`). `load_typed(path,
  parts_class)`: its vessel with typed parts (`hs project types <top file>` writes the class).
  `texts` maps a file to an unsaved text that the loader takes in place of the file on the
  disk. `store` keeps the results of the costly steps (`hydrosandbox.craft.steps`); with
  `costly="kept"` no costly step runs: the distances that the store does not have wait
  (`Craft.waiting`, `Waiting`) and `measure(craft, store)` puts them in.
- `read(path, texts=None)`: the text pass alone, as a `Text`, also when the craft does not
  build: the descriptions, the tables, the errors, the `Span` and the `ValueOrigin` of each
  value (`hydrosandbox.craft.result`). `Craft.names` gives the key
  that makes each final name (`Made`).
- `Craft.placements`: where the top file places each piece (`Placement`: the offset, the frame,
  the mirror, the final names of each thing). `piece_values(craft, use)`: the values that a
  piece writes and reads. `piece_scene(scene, craft, use)`: the picture of a piece as its file
  writes it (`hs.export.PieceScene`), from the scene of the craft.
- `points(craft)`: the points `<part>.first.le` (and `te`, `qc`, `last`) of each foil and
  strut, by final name, as a formula of the top file gives them.
- `reference(craft, name, budget=..., store=None)`: the triangles of a reference of the craft
  (`hs.reference.read`), with each error placed in the craft file
  (`hydrosandbox.craft.references`).
- `distances(craft, mesh, tolerance_m=..., cap_m=None, store=None)`: the distance of each foil,
  strut and pod of the mesh to the references with `measure: true`, and its numbers (a
  measure; `hydrosandbox.craft.references`).
- `hydrosandbox.craft.files`: reads one YAML file or one CSV table, with the origin (file, line,
  column) of each value.

`import hydrosandbox` imports this package. It does not import `ruamel`: the module `files`
imports it inside its functions.
"""

from hydrosandbox.craft import steps
from hydrosandbox.craft.build import Craft, load, load_typed, measure, points
from hydrosandbox.craft.files import KeyPath, Origin, Span, Table, read_table, read_yaml
from hydrosandbox.craft.place import Placement
from hydrosandbox.craft.references import distances, reference
from hydrosandbox.craft.result import Made, Text, ValueOrigin, piece_scene, piece_values, read
from hydrosandbox.craft.steps import Waiting

__all__ = ["Craft", "KeyPath", "Made", "Origin", "Placement", "Span", "Table", "Text",
           "ValueOrigin", "Waiting", "distances", "load", "load_typed", "measure",
           "piece_scene", "piece_values", "points", "read", "read_table", "read_yaml",
           "reference", "steps"]
