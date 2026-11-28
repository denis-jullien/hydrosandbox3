"""Make the five station tables of the MiniPOC files (`minipoc.yaml`, `aft.yaml`,
`front_strut.yaml`) from `vessels/minipoc/define.py`.

`pixi run python -m vessels.minipoc.make_tables` writes the tables that do not exist;
`--replace` writes all five again. It reads the steps of `define.py` (`_read_files`, `_sources`,
`_strut_foot`, `_refined`, `minipoc`) and writes the span coordinates that `define.py` gives to
`GombocSurface.cut`, rounded to 1e-15 m (the round-off of the steps; the sections stay those
of `define.py` to 1e-12, `tests/vessels/test_minipoc_files.py`). A place that the files
can say by a name is written as the name.

The tables are data of the craft: after this script, a person can edit them. Then the test
`test_the_station_tables_are_those_of_define_py` fails, and the person changes it too.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

import numpy as np

from vessels.minipoc import define

TABLES = ("front_foil.stations.csv", "front_strut.stations.csv", "rudder.stations.csv",
          "elevator.stations.csv", "pod.stations.csv")


def _number(value: float) -> str:
    """`value` (m) rounded to 1e-15 m, as the shortest text of that float."""
    return repr(round(value, 15) + 0.0)  # + 0.0: no negative zero


def _table(header: str, rows: Sequence[tuple[str, str]]) -> str:
    return header + "\n" + "".join(f"{a},{b}\n" for a, b in rows)


def tables() -> dict[str, str]:
    """The text of each table, by file name."""
    files = define._read_files()
    sources = define._sources(files)
    parts = define.minipoc().parts
    y_rud = float(files.positions["YRud"])

    # Front foil (define.py:467-469): the centre, the strut foot, the tip of WingOBStbd. The
    # top file gives the last two as a point of the strut and as the value `y_tip_m`.
    _, tip_y = sources.front_foil.range_m()
    junction_y = parts.front_strut_stbd.sections[-1].le_m[1]
    if define._refined(sources.front_foil, [0.0, junction_y, tip_y]) != [0.0, junction_y, tip_y]:
        raise ValueError("define.py splits the front foil: write its rows as numbers")
    front_foil = _table("element,at_y_m", [("WingIBStbd", "0.0"),
                                           ("WingIBStbd", "front_strut_stbd.last.le.y"),
                                           ("WingOBStbd", "y_tip_m")])

    # Front strut (define.py:457-460): the top of StrutStbd to the foot on the mean surface of
    # the front foil (`_strut_foot`). Body z: the piece has no z offset.
    foot = define._strut_foot(sources, sources.front_foil.section.base())
    top, _ = sources.front_strut_stbd.range_m()
    strut_z = define._refined(sources.front_strut_stbd, [top, foot.z_m])
    front_strut = _table("element,at_z_m", [("StrutStbd", _number(z)) for z in strut_z])

    # Rudder (define.py:516-520): RUDDER_SECTIONS heights from the top to the foot of AftStrut.
    rudder_top, rudder_foot = sources.rudder_stbd.range_m()
    rudder_z = define._refined(
        sources.rudder_stbd, np.linspace(rudder_top, rudder_foot, define.RUDDER_SECTIONS).tolist())
    rudder = _table("element,at_z_m", [("AftStrut", _number(z)) for z in rudder_z])

    # Elevator (define.py:521-528): port tip to starboard tip, the root at the leg (y = YRud).
    # In the axes of the aft piece: y - YRud.
    leg_y = parts.rudder_stbd.sections[0].le_m[1]
    _, elevator_tip = sources.elevator_stbd.range_m()
    outboard = define._refined(sources.elevator_stbd, [leg_y, elevator_tip])
    elevator_y = [2.0 * leg_y - y for y in reversed(outboard[1:])] + outboard
    elevator = _table("element,at_y_m", [
        ("AftElevatorPort" if y <= leg_y else "AftElevatorStbd", _number(y - y_rud))
        for y in elevator_y])

    # Pod (define.py:565-569): distance from the nose, radius.
    pod = _table("x_m,radius_m", [(_number(x), _number(r)) for x, r in parts.pod_stbd.stations])
    return dict(zip(TABLES, (front_foil, front_strut, rudder, elevator, pod), strict=True))


def main(argv: Sequence[str]) -> int:
    """Write the tables into the folder of this script and print the name of each."""
    replace = "--replace" in argv
    for name, text in tables().items():
        path = define.HERE / name
        if path.exists() and not replace:
            print(f"{path} exists: not replaced (give --replace)")
            continue
        path.write_text(text)
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
