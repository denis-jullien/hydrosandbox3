"""Write the key reference of `docs/write-a-craft.md`: one row for each key of a craft file and
one row for each kind of table, made from the key table `hydrosandbox.craft.keys`.

Run: `pixi run python scripts/craft_keys.py`

The reference is the text between the two marker lines `BEGIN` and `END` of the guide. The script
replaces that text and nothing else. `tests/test_guide.py` checks that the text is equal to
`reference()`, so that the guide cannot drift from the key table.
"""

from collections.abc import Iterator
from pathlib import Path

from hydrosandbox.craft.keys import ANGLE_UNITS, COLUMNS, KEYS, PIECE_REFUSED, THINGS, Fields, Key

ROOT = Path(__file__).parents[1]
GUIDE = ROOT / "docs" / "write-a-craft.md"
BEGIN = "<!-- key reference: made by scripts/craft_keys.py, do not edit by hand -->"
END = "<!-- end of the key reference -->"

_THING = {"axes": "axes map", **THINGS}


def _form(key: Key) -> str:
    """The form of a value of `key`, in a few words."""
    match key.kind:
        case "number":
            return "number or formula"
        case "integer":
            return "whole number or formula"
        case "text":
            return "text"
        case "texts":
            return "list of texts"
        case "bool":
            return "`true` or `false`"
        case "path":
            return "file path"
        case "choice":
            return "one of " + ", ".join(f"`{c}`" for c in key.choices)
        case "name":
            word = _THING[key.refers]
            return f"name of {'an' if word[0] in 'aeiou' else 'a'} {word}"
        case "pair":
            return "`[low, high]`"
        case "vec3":
            return "`[x, y, z]`"
        case "mat3":
            return "three rows of three numbers"
        case "position":
            return "position: `[x, y, z]`, a point, or `{in, at_m}`"
        case "axes":
            return "name of an axes map, or an axes map"
        case "map":
            return "map"
        case _:
            each = f", each a {_form(key.item)}" if key.item and key.item.kind == "texts" else ""
            return "map of named entries" + each


def _limits(key: Key) -> str:
    words = []
    if key.low is not None:
        words.append(f"{'>' if key.open_low else '>='} {key.low:g}")
    if key.high is not None:
        words.append(f"{'<' if key.open_high else '<='} {key.high:g}")
    return " and ".join(words)


def _names(name: str, key: Key) -> str:
    if key.angle:
        return " or ".join(f"`{name}_{unit}`" for unit in ANGLE_UNITS)
    return f"`{name}`"


def _rows(fields: Fields, prefix: str) -> Iterator[str]:
    """One row for each key of `fields`, then the rows of its maps, depth first."""
    groups = {name: group for group in fields.one_of for name in group}
    for name, key in fields.keys.items():
        path = f"{prefix}{name}"
        if name in groups:
            need = "one of " + ", ".join(f"`{n}`" for n in groups[name])
        elif key.required and fields.by_kind:
            kinds = [k for k, names in fields.by_kind.items() if name in names]
            need = "yes" if len(kinds) == len(fields.by_kind) else "for " + ", ".join(kinds)
        else:
            need = "yes" if key.required else ""
        kinds = [k for k, names in fields.by_kind.items() if name in names]
        doc = key.doc.replace("|", "\\|")
        if fields.by_kind and len(kinds) < len(fields.by_kind):
            doc += " Parts: " + ", ".join(kinds) + "."
        yield f"| {_names(path, key)} | {_form(key)} | {need} | {_limits(key)} | {doc} |"
        if key.fields is not None and key.kind in ("map", "axes"):
            yield from _rows(key.fields, f"{path}.")
        if key.kind == "named" and key.item is not None and key.item.fields is not None:
            yield from _rows(key.item.fields, f"{path}.<name>.")


def _columns() -> Iterator[str]:
    for kind, columns in COLUMNS.items():
        need = [f"`{c}`" for c in columns.required]
        if columns.one_of:
            need.append("one of " + ", ".join(f"`{c}`" for c in columns.one_of))
        optional = [f"`{c}`" for c in columns.optional]
        optional += [" or ".join(f"`{stem}_{u}`" for u in ANGLE_UNITS) for stem in columns.angles]
        if columns.other:
            optional.append("any other column (not read)")
        yield (f"| `{kind}` | {', '.join(need)} | {', '.join(optional)} | "
               f"{columns.doc} |")


def reference() -> str:
    """The text of the key reference, between the two marker lines (not included)."""
    lines = [
        "",
        "Each key of a top file, with its path. `<name>` is a name that you choose. A piece has",
        f"the same keys, except {', '.join(f'`{k}`' for k in PIECE_REFUSED)}. \"Must be there\"",
        "is checked on the merged craft: one file can leave a key to another file.",
        "",
        "| Key | Form | Must be there | Limits | What it is |",
        "|---|---|---|---|---|",
        "| `header.format` | `1` | yes, in each file | | The version of the format. |",
        ("| `header.includes` | list of file paths | | | The files that this file includes, "
         "read first, in this order. |"),
        *_rows(KEYS, ""),
        "",
        "The kinds of table. The kind follows the part: typed stations (no `from`), a part",
        "from a `.foil` source, a part cut from a solid, a pod, a propeller curve.",
        "",
        "| Table | Columns that must be there | Optional columns | What it is |",
        "|---|---|---|---|",
        *_columns(),
        "",
    ]
    return "\n".join(lines)


def written(text: str) -> str:
    """`text` (the guide) with the key reference between its two marker lines made again."""
    head, found, rest = text.partition(BEGIN + "\n")
    _, found_end, tail = rest.partition(END)
    if not found or not found_end:
        raise SystemExit(f"{GUIDE}: the two marker lines of the key reference are not there")
    return head + BEGIN + "\n" + reference() + "\n" + END + tail


if __name__ == "__main__":
    GUIDE.write_text(written(GUIDE.read_text()))
    print(GUIDE.relative_to(ROOT))
