"""Measure again the numbers of `vessels/kitefoil/kitefoil.py` that come from its STEP file
(final review of stage 3, design review I5). Run it after a change of the STEP file:

    pixi run python scripts/measure_kitefoil.py [STORE_FOLDER]

A store folder keeps the cuts (as `hs.mesh(..., store=)`); with no folder the cuts are kept in
the memory of the process only. It prints, each with the number that the craft file holds:

- the solids of the STEP file: the name, the box (min and max) in the axes of the craft file (x
  aft, y to starboard, z up; metres) and the volume;
- the elevator: the `span_m` of the flap of the stabiliser for its two ends, at the y of the
  craft file `PLANE_Y_M - FLAP_FROM_PLANE_M` and `PLANE_Y_M + FLAP_FROM_PLANE_M`. The value is
  `eta_at(y) x length_m` of the stabiliser of the craft, measured from the end of the part that
  is nearer to the plane y = 0 (ruling W10: here the port end). The craft turns the part to
  body axes; for this file the body y is the y of the file (`AXES`: starboard `+y`);
- the mast: `inset_m` (the top first, then the foot: the order of the body axes, from the top
  down) for the end cuts at the z of the craft file `MAST_CUTS_Z_M`.

The `eta` and the `length_m` of a solid part come from the leading-edge line through the cuts of
its first set (`FIRST_CUTS` and `END_INSET` of `hydrosandbox.cad.solid_file`). A change of these
rules moves the `span_m` of the elevator, with no other message.

Not measured here: no tool of the package gives them. The stations of the fuselage (the CAD
binding of stage 2, deleted) and the numbers of the body (the earlier project hydrosandbox2;
`hs cad solids` gives volumes, not centres or second moments).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import hydrosandbox as hs
from hydrosandbox.cad.session import open_step
from hydrosandbox.cad.solid_file import SolidShape
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[1]
CRAFT_FILE = ROOT / "vessels" / "kitefoil" / "kitefoil.py"
STEP = ROOT / "vessels" / "kitefoil" / "assets" / "V05_final_view_003_clean2.STEP"
PLANE_Y_M = 0.088
"""The plane of symmetry of the craft in the axes of the craft file (assets/SOURCES.md)."""
FLAP_FROM_PLANE_M = 0.08471
"""The ends of the elevator from the plane of symmetry (hydrosandbox2 kitefoil.py:109-112)."""
MAST_SOLID = "Sweep-Körper[1]"
MAST_CUTS_Z_M = (0.8995, 0.0030)
"""The z of the two end cuts of the mast in the craft file: 0.5 mm below the board plate (z
0.9000 m) and 0.5 mm above the flat foot face (z 0.0025 m), as the typed kitefoil."""


@dataclass(frozen=True)
class Solid:
    """One solid of the STEP file: its name, its box in the axes of the craft file (m) and its
    volume (m3)."""

    name: str
    box_min_m: tuple[float, float, float]
    box_max_m: tuple[float, float, float]
    volume_m3: float


@dataclass(frozen=True)
class Measured:
    """The numbers that the craft file holds, measured again from the STEP file, and the
    numbers of the loaded craft (`craft_span_m`, `craft_inset_m`) to compare."""

    solids: tuple[Solid, ...]
    elevator_span_m: tuple[float, float]
    elevator_eta: tuple[float, float]
    stabiliser_length_m: float
    mast_inset_m: tuple[float, float]
    craft_span_m: tuple[tuple[str, tuple[float, float]], ...]
    craft_inset_m: tuple[float, float]


def solids(step: Path = STEP) -> tuple[Solid, ...]:
    """The solid table of `step` in the axes of the craft file: a placement with the axes of
    the file (no turn) in millimetres, so the boxes are in the axes of the file, in metres."""
    with open_step(step, hs.Placement(unit="mm")) as session:
        rows, names = session.solids(), session.solid_names()
    return tuple(Solid(name, row.bbox_min_m, row.bbox_max_m, row.volume_m3)
                 for name, row in zip(names, rows, strict=True))


def measure(store: Store | None = None, step: Path = STEP) -> Measured:
    """The numbers of the module docstring for the craft file `CRAFT_FILE`."""
    table = solids(step)
    craft = hs.load(CRAFT_FILE).craft
    shape = craft.part("stabiliser", hs.Foil).shape
    assert isinstance(shape, SolidShape)
    ys = (PLANE_Y_M - FLAP_FROM_PLANE_M, PLANE_Y_M + FLAP_FROM_PLANE_M)
    etas = tuple(shape.eta_at(y, store=store) for y in ys)
    length = shape.length_m
    first, last = (shape.coordinate_at(eta, store=store) for eta in (0.0, 1.0))
    if abs(first) <= abs(last):  # eta 0 is the end nearer to the plane y = 0
        spans = tuple(eta * length for eta in etas)
    else:
        spans = tuple(sorted((1.0 - eta) * length for eta in etas))
    (mast,) = [solid for solid in table if solid.name == MAST_SOLID]
    top, foot = MAST_CUTS_Z_M
    inset = (mast.box_max_m[2] - top, foot - mast.box_min_m[2])
    mast_shape = craft.part("mast", hs.Strut).shape
    assert isinstance(mast_shape, SolidShape) and mast_shape.source.inset_m is not None
    span_m = craft.thing("elevator", hs.Flap).span_m
    assert span_m is not None
    return Measured(table, (spans[0], spans[1]), (etas[0], etas[1]), length, inset, span_m,
                    mast_shape.source.inset_m)


def main() -> int:
    store = Store(Path(sys.argv[1])) if len(sys.argv) > 1 else None
    found = measure(store)
    print(f"STEP file: {STEP.relative_to(ROOT)}; axes of the craft file (x aft, y to starboard, "
          "z up), metres")
    print(f"{'solid':<28}  {'box min (m)':<36}  {'box max (m)':<36}  {'volume (m3)':>11}")
    for solid in found.solids:
        low = ", ".join(f"{v:.7f}" for v in solid.box_min_m)
        high = ", ".join(f"{v:.7f}" for v in solid.box_max_m)
        print(f"{solid.name:<28}  {low:<36}  {high:<36}  {solid.volume_m3:>11.4e}")
    print(f"elevator span_m: ({found.elevator_span_m[0]:.10f}, {found.elevator_span_m[1]:.10f}) "
          f"m at y {PLANE_Y_M:g} -+ {FLAP_FROM_PLANE_M:g} m (eta {found.elevator_eta[0]:.10f}, "
          f"{found.elevator_eta[1]:.10f}; leading-edge line {found.stabiliser_length_m:.5f} m)")
    print(f"  the craft file: span_m={dict(found.craft_span_m)}")
    print(f"mast inset_m: ({found.mast_inset_m[0]:.7f}, {found.mast_inset_m[1]:.7f}) m for the "
          f"end cuts at z {MAST_CUTS_Z_M[0]:g} and {MAST_CUTS_Z_M[1]:g} m")
    print(f"  the craft file: inset_m=({found.craft_inset_m[0]:.7f}, "
          f"{found.craft_inset_m[1]:.7f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
