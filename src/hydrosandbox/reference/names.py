"""`numbered`: the rule of the names of the groups of a reference, as `match` of a reference
(`hs.Reference`) gives them."""

from collections.abc import Sequence

__all__ = ["numbered"]


def numbered(names: Sequence[str]) -> list[str]:
    """The names with `#2`, `#3`, ... on the second, third, ... use of one name, in the order of
    `names` (the order of the groups of a reference: for a STEP file the order of the kernel):
    the names of the groups of a reference, as `match` gives them."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}#{seen[name]}")
    return out
