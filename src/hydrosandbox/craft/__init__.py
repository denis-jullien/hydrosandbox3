"""Craft files: the loader that reads a craft from YAML and CSV files that a person edits.

- `load(path, texts=None)`: the craft of a top file, as a `Craft` with the vessel of the core
  (`hydrosandbox.craft.build`). `load_typed(path, parts_class)`: its vessel with typed parts
  (`hs project types <top file>` writes the class). `texts` maps a file to an unsaved text that
  the loader takes in place of the file on the disk.
- `read(path, texts=None)`: the text pass alone, as a `Text`, also when the craft does not
  build: the descriptions, the tables, the errors, the `Span` and the `ValueOrigin` of each
  value (`hydrosandbox.craft.place`, `hydrosandbox.craft.text`). `Craft.names` gives the key
  that makes each final name (`Made`).
- `hydrosandbox.craft.files`: reads one YAML file or one CSV table, with the origin (file, line,
  column) of each value.

`import hydrosandbox` imports this package. It does not import `ruamel`: the module `files`
imports it inside its functions.
"""

from hydrosandbox.craft.build import Craft, load, load_typed
from hydrosandbox.craft.files import KeyPath, Origin, Span, Table, read_table, read_yaml
from hydrosandbox.craft.place import Made, read
from hydrosandbox.craft.text import Text, ValueOrigin

__all__ = ["Craft", "KeyPath", "Made", "Origin", "Span", "Table", "Text", "ValueOrigin", "load",
           "load_typed", "read", "read_table", "read_yaml"]
