"""A `.foil` document with the span parameter of one element reversed (rule 1 of the POC craft
design, 6.1): the test helper of the flag `IsSectionFlipped`.

A clamped B-spline with the breaks `b` and the control values `B`, read at `b0 + b_last - t`, is
the clamped B-spline with the breaks `b0 + b_last - b` in reverse order and the control values in
reverse order. So the element of the copy has the same shape as the element of the document, and
its `t = 0` end is the `t = 1` end of the element of the document.

The helper changes the laws that the reader reads: the rondure (`tKU`, `B`, `tStations`) and each
law of `LAWS` (`B`, `stationFlags`: the active stations are the breaks of a law, so the flags go in
reverse order with the stations). It sets `IsSectionFlipped` to false. The other keys of the
element stay as they are: the reader does not read them.
"""

from __future__ import annotations

import copy
from typing import Any

from hydrosandbox.importers.gomboc import LAWS


def reversed_element(document: dict[str, Any], name: str) -> dict[str, Any]:
    """A copy of the `.foil` document `document` (the JSON value) with the span parameter of the
    element `name` reversed and its flag `IsSectionFlipped` false. The document does not
    change."""
    out = copy.deepcopy(document)
    (element,) = [e for e in out["Elements"] if e["Name"] == name]
    rondure = element["Rondure"]
    t0, t1 = rondure["tKU"][0], rondure["tKU"][-1]

    def mirror(values: list[float]) -> list[float]:
        return [t0 + t1 - t for t in reversed(values)]

    rondure["tKU"] = mirror(rondure["tKU"])
    rondure["tStations"] = mirror(rondure["tStations"])
    rondure["B"] = list(reversed(rondure["B"]))
    for law in LAWS:
        entry = element[law]
        entry["B"] = list(reversed(entry["B"]))
        entry["stationFlags"] = list(reversed(entry["stationFlags"]))
    element["IsSectionFlipped"] = False
    return out
