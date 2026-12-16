"""The SiFly craft file `vessels/sifly/sifly.py` (SiFly design sections 5.1 to 5.10, 9.2, 10;
tests T-1 to T-5, T-8 and G5). The craft file is in body axes (+x forward, +y starboard, +z
down), so the expected values are the values of the design tables as they are."""

import csv
import hashlib
import importlib.util
import math
import re
import tempfile
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.parts import panel_range
from hydrosandbox.sim.body import mass_matrix, totals_of

ROOT = Path(__file__).resolve().parents[2]
CRAFT_FILE = ROOT / "vessels" / "sifly" / "sifly.py"
SOURCES = ROOT / "vessels" / "sifly" / "assets" / "SOURCES.md"
BSERIES = Path(__file__).resolve().parent / "data" / "bseries_lewandowski2004_appB.csv"
DEG = math.pi / 180.0


@pytest.fixture(scope="module")
def loaded() -> hs.Loaded:
    return hs.load(CRAFT_FILE, params={})


@pytest.fixture(scope="module")
def module() -> ModuleType:
    """The craft file as a module, for its literals. Nothing runs at its import (design C1)."""
    spec = importlib.util.spec_from_file_location("sifly_craft_file", CRAFT_FILE)
    assert spec is not None and spec.loader is not None
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def _plain(params: dict[str, float]) -> tuple[hs.Craft, hs.Solve]:
    """The craft and the solve of the file with no drag tables (the kept tables need a store and
    a maker)."""
    each = hs.load(CRAFT_FILE, params=params)
    assert each.solve is not None
    return each.craft, each.solve.with_(tables=None)


def test_the_craft_file_loads_from_another_folder(loaded, monkeypatch):
    # The craft file reads `assets/e837.dat` from its own folder, not from the current folder.
    with tempfile.TemporaryDirectory() as folder:
        monkeypatch.chdir(folder)
        other = hs.load(CRAFT_FILE, params={})
    assert other.craft.id == loaded.craft.id
    for part in loaded.craft.lifting_parts():
        assert part.source is None  # typed sections, no outside shape file
        assert part.declared_at.startswith(f"{CRAFT_FILE}:")
    assert loaded.craft.references == ()  # no board STL (ruling PR5, open point O7)


@pytest.mark.parametrize(("full_band", "expected"), [
    (0, (0.005, 6.0, (4.0, 11.2), 4)),       # T1, design 5.9: the rule gives 4
    (1, (0.0025, 8.0, (4.2, 15.0), 6)),      # T2, design 5.9: the rule gives 5, set to 6
])
def test_all_gates_pass(full_band, expected):
    # T-1, way C. The suite turns a JunctionWarning into an error (pyproject.toml), so a mesh
    # with a junction warning fails here.
    craft, solve = _plain({"full_band": full_band})
    assert (solve.dt_s, solve.reference_speed_ms, solve.speed_range_ms,
            solve.part(craft, "main_foil").chordwise) == expected
    made = hs.mesh(craft, solve)
    assert made.report.passed, made.report.table()
    assert all(result.passed for result in made.report.results), made.report.table()
    assert made.report.junctions == ()


def _station_digest(rows: tuple[tuple[float, ...], ...]) -> str:
    """The digest of `vessels/sifly/assets/SOURCES.md`: one line for each row, each value with
    the format `{v:.10f}`, values joined by a comma, lines by a line feed, UTF-8, SHA-256."""
    text = "\n".join(",".join(f"{v:.10f}" for v in row) for row in rows)
    return hashlib.sha256(text.encode()).hexdigest()


def test_the_station_digest(module):
    # T-2: the literals of the craft file are the output of the S2 clean-up code.
    (line,) = [each for each in SOURCES.read_text().splitlines()
               if each.startswith("station digest: ")]
    written = line.removeprefix("station digest: ").strip("`")
    assert len(module.MAIN_STATIONS) == 15
    assert all(len(row) == 5 for row in module.MAIN_STATIONS)
    assert len(module.MAST_TOP) == len(module.MAST_FOOT) == 3
    assert _station_digest((*module.MAIN_STATIONS, module.MAST_TOP, module.MAST_FOOT)) == written


def test_the_mass(loaded):
    # T-3: the platform body and the ballast, design 5.5. The sum is made here by the
    # parallel-axis rule (S2 `P/definition.py:38-49`), apart from the code of the package.
    totals = totals_of(mass_matrix(loaded.craft, {}))
    parts = ((30.0, np.array([-0.1515, 0.0, 0.13]), np.diag([2.461, 7.331, 6.164])),
             (7.0, np.array([0.7, 0.0, -0.1471]), np.zeros((3, 3))))
    mass = sum(m for m, _, _ in parts)
    cg = sum(m * at for m, at, _ in parts) / mass
    inertia = np.zeros((3, 3))
    for m, at, own in parts:
        d = at - cg
        inertia += own + m * (float(d @ d) * np.eye(3) - np.outer(d, d))
    assert totals.mass_kg == 37.0
    np.testing.assert_allclose(totals.cg_m, (0.0095946, 0.0, 0.0775757), rtol=0.0, atol=1e-6)
    np.testing.assert_allclose(totals.inertia_cg_kgm2, inertia, rtol=1e-9, atol=0.0)
    np.testing.assert_allclose(totals.inertia_cg_kgm2,
                               [[2.89680, 0.0, 1.33918], [0.0, 11.88196, 0.0],
                                [1.33918, 0.0, 10.27916]], rtol=0.0, atol=1e-5)


def _bseries(kind: str, j: np.ndarray, pitch: float, area: float, blades: float) -> np.ndarray:
    """`K = sum C J^s (P/D)^t (AE/A0)^u Z^v` over the rows of `kind` of the transcribed table."""
    with BSERIES.open() as handle:
        rows = [row for row in csv.DictReader(handle) if row["kind"] == kind]
    return sum((float(row["C"]) * j ** int(row["s"]) * pitch ** int(row["t"])
                * area ** int(row["u"]) * blades ** int(row["v"]) for row in rows),
               np.zeros_like(j))


def test_the_open_water_record(loaded, module):
    # T-4: the cubics of the craft file are the B-series of lewandowski2004 Appendix B (p. 136)
    # at P/D 1.4, AE/A0 0.50, Z 3 (design 9.2). Each term has s <= 3: the series is a cubic in J.
    with BSERIES.open() as handle:
        kinds = [row["kind"] for row in csv.DictReader(handle)]
    assert (kinds.count("kt"), kinds.count("kq"), len(kinds)) == (39, 47, 86)
    assert (module.PITCH_RATIO, module.AREA_RATIO, module.BLADES) == (1.4, 0.50, 3)
    record = loaded.craft.part("shaft", hs.Propeller).open_water
    assert record is not None
    assert (record.j_range, record.wake_fraction) == ((0.0, 1.50), 0.0)
    j = np.linspace(0.0, 1.5, 31)
    for kind, cubic in (("kt", record.kt), ("kq", record.kq)):
        series = _bseries(kind, j, 1.4, 0.50, 3)
        assert np.max(np.abs(np.polyval(cubic[::-1], j) - series)) < 1e-12, kind
    assert abs(np.polyval(record.kt[::-1], 1.5074)) < 1e-4  # KT = 0 at J 1.5074


def test_the_names(loaded):
    # T-5: the names of the contract (design 5.3).
    craft = loaded.craft
    assert craft.name == "sifly" and craft.axes == hs.Axes.BODY
    assert craft.part_names() == ("main_foil", "mast", "pod", "elevator", "shaft", "ballast",
                                  "a121_left", "a121_right", "vn300")
    elevator = craft.part("elevator", hs.Foil)
    assert [panel.name for panel in elevator.panels] == ["elevator_p", "elevator_s"]
    assert elevator.flaps == () and craft.mechanism == ()
    for name, sections in (("elevator_p", (0, 1)), ("elevator_s", (5, 6))):
        panel = craft.thing(name, hs.MovingPanel)
        assert panel_range(panel) == sections
        assert panel.pivot_x_over_c == 0.25
        assert panel.limits_rad == (-20 * DEG, 20 * DEG)
    assert [(a.name, [t.name for t in a.drives], a.time_constant_s, a.limits)
            for a in craft.actuators] == [("servo_p", ["elevator_p"], 0.02, None),
                                          ("servo_s", ["elevator_s"], 0.02, None),
                                          ("esc", ["shaft"], 0.1, None)]
    assert craft.part("shaft", hs.Propeller).limits_revps == (0.0, 90.0)
    assert {str(control) for control in craft.controls()} == {
        "elevator_p_cmd", "elevator_s_cmd", "shaft_cmd"}
    assert craft.part("a121_left", hs.HeightRadar).position_m == (0.0, -0.15, 0.0)
    assert craft.part("a121_right", hs.HeightRadar).position_m == (0.0, 0.15, 0.0)
    for name in ("a121_left", "a121_right"):
        assert craft.part(name, hs.HeightRadar).boresight == (0.0, 0.0, 1.0)
    assert craft.part("vn300", hs.Vn300).position_m == (-0.1515, 0.0, -0.06355)
    assert loaded.params == (hs.Parameter("elevator_way_a", 0.0, 0.0, 1.0, 0.0),
                             hs.Parameter("full_band", 0.0, 0.0, 1.0, 0.0))


def test_the_parts_of_table_5_4(loaded, module):
    craft = loaded.craft
    main = craft.part("main_foil", hs.Foil)
    assert len(main.sections) == 15
    # The wiring only: each section is made from its row of MAIN_STATIONS. The values of the
    # rows are pinned by the digest of `test_the_station_digest`.
    for section, (y, chord, x_le, z_le, twist_deg) in zip(main.sections, module.MAIN_STATIONS,
                                                          strict=True):
        assert section.le_m == (x_le, y, z_le) and section.chord_m == chord
        assert section.twist_rad == math.radians(twist_deg)
        assert section.airfoil.name == "EPPLER E837 HYDROFOIL AIRFOIL"
    mast = craft.part("mast", hs.Strut)
    assert [(s.le_m, s.chord_m, s.twist_rad, s.airfoil.name) for s in mast.sections] == [
        ((-0.3116639660927353, 0.0, 0.01356572753906255), 0.12343152064928664, 0.0, "NACA 0016"),
        ((-0.3116639660927353, 0.0, 0.7690561566472787), 0.12343152064928664, 0.0, "NACA 0016")]
    pod = craft.part("pod", hs.Pod)
    assert pod.nose_m == (-0.1658046373414247, 0.0, 0.7690561566472787)
    assert pod.stations == tuple(zip(
        (0.0, 0.0158, 0.0384, 0.0611, 0.0837, 0.1064, 0.129, 0.1516, 0.1856, 0.2309, 0.344,
         0.4006, 0.4233, 0.4459, 0.4504),
        (0.0, 0.0094, 0.0137, 0.0164, 0.0203, 0.027, 0.0283, 0.0327, 0.0353, 0.0362, 0.0361,
         0.0371, 0.037, 0.035, 0.0), strict=True))
    shaft = craft.part("shaft", hs.Propeller)
    assert (shaft.position_m, shaft.diameter_m, shaft.axis) == (
        (-0.6587, 0.0, 0.7682), 0.140, (1.0, 0.0, 0.0))
    ballast = craft.part("ballast", hs.PointMass)
    assert (ballast.mass_kg, ballast.position_m) == (7.0, (0.7, 0.0, -0.1471))
    body = craft.body
    assert (body.mass_kg, body.cg_m) == (30.0, (-0.1515, 0.0, 0.13))
    assert body.inertia_cg_kgm2 == ((2.461, 0.0, 0.0), (0.0, 7.331, 0.0), (0.0, 0.0, 6.164))


ELEVATOR_ROWS = ((-0.30, 0.0897), (-0.1444, 0.1184), (-0.1425, 0.1487), (0.0, 0.1750),
                 (0.1425, 0.1487), (0.1444, 0.1184), (0.30, 0.0897))
"""Design 5.4.3: (y, chord) of the 7 sections of the welded elevator, port to starboard."""


def test_the_elevator_sections(loaded):
    elevator = loaded.craft.part("elevator", hs.Foil)
    assert len(elevator.sections) == 7
    for section, (y, chord) in zip(elevator.sections, ELEVATOR_ROWS, strict=True):
        assert section.chord_m == chord and section.twist_rad == 0.0
        assert section.le_m == (-0.7508 + chord / 4, y, 0.8840)
        assert section.airfoil.name == "NACA 0018"


def test_way_a(loaded):
    # T-8: the elevator as the S2 definition has it, three foils and two joints. The same
    # thing names, so the same commands. The ends of the panels and of the centre are not joined
    # (no `ends_on`): the mesh gives 4 junction warnings, by design.
    craft, solve = _plain({"elevator_way_a": 1})
    assert craft.part_names() == ("main_foil", "mast", "pod", "elevator_centre",
                                  "elevator_panel_p", "elevator_panel_s", "shaft", "ballast",
                                  "a121_left", "a121_right", "vn300")
    assert [joint.name for joint in craft.mechanism] == ["elevator_p", "elevator_s"]
    for joint, sign in zip(craft.mechanism, (-1.0, 1.0), strict=True):
        assert isinstance(joint, hs.Joint)
        assert joint.at_m == (-0.7508, sign * 0.1435, 0.8840) and joint.axis == (0.0, 1.0, 0.0)
        assert joint.limits_rad == (-20 * DEG, 20 * DEG)
    centre = craft.part("elevator_centre", hs.Foil)
    assert [(s.le_m[1], s.chord_m) for s in centre.sections] == [
        (-0.1435, 0.1487), (0.0, 0.1750), (0.1435, 0.1487)]
    for name, joint, rows in (("elevator_panel_p", "elevator_p", ((-0.30, 0.0897),
                                                                  (-0.1435, 0.1184))),
                              ("elevator_panel_s", "elevator_s", ((0.1435, 0.1184),
                                                                  (0.30, 0.0897)))):
        panel = craft.part(name, hs.Foil)
        assert isinstance(panel.on, hs.Joint) and panel.on.name == joint
        assert [(s.le_m[1], s.chord_m) for s in panel.sections] == list(rows)
    assert [(a.name, [t.name for t in a.drives]) for a in craft.actuators] == [
        ("servo_p", ["elevator_p"]), ("servo_s", ["elevator_s"]), ("esc", ["shaft"])]
    assert {str(control) for control in craft.controls()} == {
        "elevator_p_cmd", "elevator_s_cmd", "shaft_cmd"}
    with pytest.warns(hs.JunctionWarning) as caught:
        made = hs.mesh(craft, solve)
    assert len([w for w in caught if issubclass(w.category, hs.JunctionWarning)]) == 4
    assert made.report.passed, made.report.table()
    assert craft.id != loaded.craft.id


ASSUMED = ("E837_DAT", "MAST_FOOT", "PANEL_LIMITS_DEG", "SERVO_TAU_S", "PITCH_RATIO",
           "AREA_RATIO", "KT", "KQ", "SHAFT_LIMITS_REVPS", "ESC_TAU_S", "PLATFORM_MASS_KG",
           "BALLAST_KG", "BALLAST_AT_M", "VN300_AT_M", "A121_LEFT_AT_M", "A121_RIGHT_AT_M")
"""The constants of the craft file that hold an assumed value (design section 10): the E837
section, the mast foot depth, the elevator travel, the servo tau, P/D, AE/A0, the B-series record
(`KT`, `KQ`), the shaft limits, the ESC tau, the platform mass, the ballast, the VN300 mount and
the A121 mounts."""

NO_ORIGIN = ("POD_NOSE", "POD_STATIONS", "WAKE_FRACTION", "PLATFORM_INERTIA_KGM2")
"""The constants with no origin (design section 10): the pod stations and nose, the wake
fraction, the platform inertia."""


def _flag_lines(name: str) -> str:
    """The line of `sifly.py` that defines `name` and the comment line above it."""
    lines = CRAFT_FILE.read_text().splitlines()
    (index,) = [k for k, line in enumerate(lines) if re.match(rf"{name}\s*=", line)]
    above = lines[index - 1] if index and lines[index - 1].lstrip().startswith("#") else ""
    return above + "\n" + lines[index]


@pytest.mark.parametrize("name", ASSUMED)
def test_each_assumed_value_is_flagged(name):
    # G5 (design section 10, Q3): each assumed value names its S2 file and line.
    assert re.search(r"# assumed: P/\S+\.py:\d+", _flag_lines(name)), name


@pytest.mark.parametrize("name", NO_ORIGIN)
def test_each_value_with_no_origin_is_flagged(name):
    assert "# no origin" in _flag_lines(name), name
