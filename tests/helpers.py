# tests/helpers.py  (shared by later tests; `tests` is on the pytest path)
from typing import NamedTuple

import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")
SEC = (hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF))
BODY_PART = hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                         inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
SERVO = hs.Servo("flap", time_constant_s=0.05, limits_rad=(-0.35, 0.35))

class Small(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    flap: hs.Servo

def small(foil=None, servo=SERVO, frames=None):
    foil = foil or hs.Foil("foil", sections=SEC, flaps=(hs.Flap(servo.angle, hinge_x_over_c=0.75),))
    return hs.Vessel("small", Small(BODY_PART, foil, servo), frames=frames)


def read_vtp(path):
    """A VTK XML PolyData file (ASCII) as plain arrays: `points`, `polys` (lists of indices),
    `verts`, `cells` and `point` (data arrays by name), `types` (by name) and the `piece`
    attributes."""
    import xml.etree.ElementTree as ET

    import numpy as np

    def find(element, path):
        found = element.find(path)
        assert found is not None, f"{path} is not in the file"
        return found

    piece = find(ET.parse(path).getroot(), "PolyData/Piece")

    def values(element):
        kind = np.int64 if element.get("type") == "Int64" else np.float64
        flat = np.array((element.text or "").split(), dtype=kind)
        size = int(element.get("NumberOfComponents", "1"))
        return flat.reshape(-1, size) if size > 1 else flat

    def cells(tag):
        if piece.find(tag) is None:
            return []
        block = {a.get("Name"): values(a) for a in find(piece, tag)}
        starts = np.concatenate(([0], block["offsets"][:-1]))
        return [block["connectivity"][s:e].tolist() for s, e in zip(starts, block["offsets"])]

    return {
        "piece": dict(piece.attrib),
        "points": values(find(piece, "Points/DataArray")),
        "polys": cells("Polys"),
        "verts": cells("Verts"),
        "cells": {a.get("Name"): values(a) for a in find(piece, "CellData")},
        "point": {a.get("Name"): values(a) for a in find(piece, "PointData")},
        "types": {a.get("Name"): a.get("type") for a in piece.iter("DataArray")},
    }
