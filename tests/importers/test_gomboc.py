# tests/importers/test_gomboc.py
# The reader of Gomboc `.foil` files, against the old reader of fcs-sandbox2.
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees, MissingKeys, UnknownKeys
from hydrosandbox.importers.gomboc import read_foil
from tests.importers.gomboc_surface import (
    GombocStations,
    clamped_bspline,
    leading_edge_body,
    station,
)

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "vessels" / "minipoc" / "assets"
FRONT = ASSETS / "front_251017_v4.foil"
AFT = ASSETS / "aft_251017_v5_5cm.foil"
REFERENCE = json.loads((Path(__file__).parent / "data" / "minipoc_fs2_stations.json").read_text())
WINGS = ("WingIBPort", "WingIBStbd", "WingOBPort", "WingOBStbd")


@pytest.fixture(scope="module")
def foils():
    return {FRONT.name: read_foil(FRONT), AFT.name: read_foil(AFT)}


def test_clamped_bspline_ends_and_partition():
    control = np.array([0.3, -1.0, 2.0, 0.7])
    t = np.array([0.0, 0.5, 1.0])
    bernstein = sum(
        math.comb(3, i) * t**i * (1.0 - t) ** (3 - i) * control[i] for i in range(4)
    )
    assert clamped_bspline(control, [0.0, 1.0], t) == pytest.approx(bernstein, abs=1e-12)

    control = np.array([1.0, -2.0, 0.5, 3.0, -0.4])
    breaks = [0.0, 0.3, 1.0]
    ends = clamped_bspline(control, breaks, [0.0, 1.0])
    assert ends == pytest.approx([control[0], control[-1]], abs=1e-12)
    eps = 1e-9
    near = clamped_bspline(control, breaks, [0.3 - eps, 0.3, 0.3 + eps])
    assert np.ptp(near) < 1e-6

    # Partition of unity: the basis functions sum to 1 at each t.
    t = np.linspace(0.0, 1.0, 41)
    basis = clamped_bspline(np.eye(5), breaks, t)
    assert basis.shape == (41, 5)
    assert basis.sum(axis=1) == pytest.approx(np.ones(41), abs=1e-12)
    assert basis.min() >= -1e-15


def test_the_reader_agrees_with_the_old_reader(foils):
    count = 0
    for record in REFERENCE["files"]:
        foil = foils[record["file"]]
        assert foil.name == record["name"]
        for wing in record["wings"]:
            stations = wing["stations"]
            t = [s["t"] for s in stations]
            if wing["reflected_from"] is None:
                element = foil.element(wing["name"])
                mirror = False
            else:
                element = foil.element(wing["reflected_from"])
                assert element.reflected_name == wing["name"]
                mirror = True
            st = station(element, t)
            le = leading_edge_body(st, (0.0, 0.0, 0.0), mirror_y=mirror)
            want_le = np.array([s["xyz_le"] for s in stations])
            want_chord = np.array([s["chord"] for s in stations])
            assert np.abs(le - want_le).max() < 1e-6, wing["name"]
            assert np.abs(st.chord_m - want_chord).max() < 1e-6, wing["name"]
            twist = np.radians([s["twist_deg"] for s in stations])
            assert st.twist_rad == pytest.approx(twist, abs=1e-12)
            sections = foil.sections_of[element.name]
            for k, s in enumerate(stations):
                section = sections[int(st.section_id[k])]
                assert section.name == s["airfoil"]
                assert len(section.shapes[_base_index(section)].xy) == s["airfoil_points"]
            count += len(stations)
    assert count == 225


def _base_index(section):
    return min(range(len(section.shapes)), key=lambda i: abs(section.shapes[i].morph_deg))


def test_front_foil_numbers(foils):
    foil = foils[FRONT.name]
    for name in WINGS:
        element = foil.element(name)
        st = station(element, np.linspace(0.0, 1.0, 25))
        assert st.chord_m == pytest.approx(np.full(25, 0.10596), abs=1e-4)
        sections = foil.sections_of[name]
        for index in st.section_id:
            section = sections[int(index)]
            assert section.name == "YAN_Minipoc_v6"
            assert section.hinge_xy == pytest.approx((0.5948, 0.0217), abs=1e-12)


def test_the_base_shape_is_a_valid_airfoil(foils):
    x = np.linspace(0.0, 1.0, 201)
    for foil in foils.values():
        for element in foil.elements:
            used = set(station(element, np.linspace(0.0, 1.0, 25)).section_id.tolist())
            for index in used:
                section = foil.sections_of[element.name][index]
                airfoil = section.base()
                assert airfoil.name == section.name
                gap = airfoil.upper[-1][1] - airfoil.lower[-1][1]
                assert 0.0 <= gap < 0.02, (section.name, gap)
                if section.name in ("StrutSec", "RudderSec"):
                    sum_y = airfoil.surface(x, "upper") + airfoil.surface(x, "lower")
                    assert np.abs(sum_y).max() < 1e-4, section.name


def test_a_reflected_element_is_listed(foils):
    aft = foils[AFT.name]
    assert aft.element("AftElevatorStbd").reflected_name == "AftElevatorPort"
    assert aft.element("AftStrut").reflected_name is None
    assert all(e.reflected_name is None for e in foils[FRONT.name].elements)


def _aft():
    return json.loads(AFT.read_text())


def _write(tmp_path, data):
    path = tmp_path / "bad.foil"
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return path


def test_bad_files_are_refused(tmp_path):
    path = _write(tmp_path, '{"Version": 3, "Name": ')
    with pytest.raises(InvalidDefinition, match="not JSON") as caught:
        read_foil(path)
    assert caught.value.data["file"] == str(path) and caught.value.data["line"] == 1

    data = _aft()
    data["Version"] = 2
    with pytest.raises(InvalidDefinition, match="Version") as caught:
        read_foil(_write(tmp_path, data))
    assert caught.value.data["key"] == "Version" and caught.value.data["value"] == 2
    assert "2" in caught.value.message

    data = _aft()
    del data["Elements"][0]["Rondure"]
    with pytest.raises(MissingKeys, match=r"Elements\[0\]\.Rondure") as caught:
        read_foil(_write(tmp_path, data))
    assert caught.value.data["key"] == "Elements[0].Rondure"
    assert caught.value.data["element"] == "AftStrut"

    data = _aft()
    data["Elements"][0]["Chord"]["B"].append(0.05)  # 5 control values on 2 active stations
    with pytest.raises(InvalidDefinition, match=r"Elements\[0\]\.Chord\.B") as caught:
        read_foil(_write(tmp_path, data))
    assert caught.value.data["key"] == "Elements[0].Chord.B" and caught.value.data["value"] == 5
    assert "4" in caught.value.message  # the count that the rule needs


# Tests added after the brief's tests: the behaviours that the brief and the dispatch mandate.

import dataclasses

from test_import_boundary import LAYERS

import hydrosandbox as hs
from hydrosandbox.errors import HsError, InvalidGeometry
from hydrosandbox.importers.gomboc import GombocSection, GombocShape


def test_importers_is_in_the_layer_table():
    assert LAYERS["importers"] == LAYERS["project"]


def test_the_source_is_the_path_as_given_and_the_sha256_of_the_bytes(foils):
    foil = foils[FRONT.name]
    assert isinstance(foil.source, hs.SourceFile)
    assert foil.source.path == str(FRONT)
    assert foil.source.sha256 == hashlib.sha256(FRONT.read_bytes()).hexdigest()
    for record in REFERENCE["files"]:  # the copies are the bytes that the old reader read
        assert foils[record["file"]].source.sha256 == record["sha256"]


def test_station_values_and_records(foils):
    foil = foils[AFT.name]
    assert [e.name for e in foil.elements] == ["AftStrut", "AftElevatorStbd"]
    strut = foil.element("AftStrut")
    st = station(strut, [0.0, 1.0])
    assert isinstance(st, GombocStations)
    # file axes: the rudder runs down (z < 0) from the origin, in the plane y = 0
    assert st.quarter_chord_yz == pytest.approx(np.array([[0.0, 0.0], [0.0, -0.3454]]), abs=1e-12)
    assert st.chord_m == pytest.approx([0.09306, 0.05], abs=1e-6)
    assert st.sweep_m[0] == pytest.approx(-0.00181, abs=1e-5)
    assert st.section_id.dtype == np.int64
    for name in ("t", "quarter_chord_yz", "chord_m", "sweep_m", "twist_rad", "section_id"):
        assert not getattr(st, name).flags.writeable, name
    assert np.asarray(station(strut, 0.5).chord_m).shape == (1,)
    with pytest.raises(dataclasses.FrozenInstanceError):
        strut.name = "x"  # pyright: ignore[reportAttributeAccessIssue]


def test_station_t_outside_the_rondure_is_refused(foils):
    strut = foils[AFT.name].element("AftStrut")
    with pytest.raises(InvalidDefinition, match="AftStrut") as caught:
        station(strut, [0.5, 1.2])
    assert caught.value.data["value"] == 1.2
    with pytest.raises(InvalidDefinition, match="not finite"):
        station(strut, [float("nan")])


def test_an_unknown_element_name_is_refused_with_the_nearest(foils):
    with pytest.raises(UnknownKeys, match="AftStrut") as caught:
        foils[AFT.name].element("AftStrt")
    assert caught.value.data["nearest"] == "AftStrut"


def test_the_names_of_the_file_are_kept_as_they_are(tmp_path):
    data = _aft()
    data["Name"] = "Aft foil v5.5cm"
    data["Elements"][0]["Name"] = "Aft strut.1"
    data["Elements"][0]["Sections"][1]["SectionName"] = "Rudder sec-2"
    foil = read_foil(_write(tmp_path, data))
    assert foil.name == "Aft foil v5.5cm"
    element = foil.element("Aft strut.1")
    section = foil.sections_of["Aft strut.1"][1]
    assert section.name == "Rudder sec-2" and section.base().name == "Rudder sec-2"
    assert station(element, [0.0]).section_id.tolist() == [1]


def test_leading_edge_body_maps_file_axes_to_body_axes():
    st = GombocStations(
        t=np.array([0.0, 1.0]),
        quarter_chord_yz=np.array([[0.1, -0.2], [-0.3, 0.4]]),
        chord_m=np.array([0.08, 0.04]),
        sweep_m=np.array([0.01, -0.02]),
        twist_rad=np.array([0.0, 0.0]),
        section_id=np.array([0, 0]),
    )
    origin = (1.0, 2.0, 3.0)
    le = leading_edge_body(st, origin)
    assert le == pytest.approx(np.array([[1.03, 1.9, 3.2], [0.99, 2.3, 2.6]]), abs=1e-12)
    # The mirror changes the sign of the body y about the file origin, before the move.
    mirrored = leading_edge_body(st, origin, mirror_y=True)
    assert mirrored == pytest.approx(np.array([[1.03, 2.1, 3.2], [0.99, 1.7, 2.6]]), abs=1e-12)
    with pytest.raises(InvalidDefinition, match="origin_m"):
        leading_edge_body(st, (0.0, 0.0))  # pyright: ignore[reportArgumentType]


def _points(loop):
    return tuple((float(x), float(y)) for x, y in loop)


def test_the_base_shape_is_the_morph_value_nearest_zero():
    loop = [[1.0, 0.002], [0.5, 0.06], [0.0, 0.0], [0.5, -0.04], [1.0, -0.002]]
    flat = [[1.0, 0.002], [0.5, 0.03], [0.0, 0.0], [0.5, -0.03], [1.0, -0.002]]
    section = GombocSection(
        "sec",
        None,
        (GombocShape(-4.0, _points(flat)), GombocShape(1.5, _points(loop))),
    )
    base = section.base()
    assert base.name == "sec"
    assert base.thickness_ratio == pytest.approx(0.1, abs=1e-12)
    with pytest.raises(InvalidDefinition, match="no shape"):
        GombocSection("empty", None, ())


def test_a_real_shape_refused_by_the_airfoil_check_is_not_bent():
    # A loop with x going back on the upper surface: `Airfoil.from_points` refuses it, and base()
    # passes the error on.
    loop = [[1.0, 0.002], [0.4, 0.06], [0.6, 0.07], [0.0, 0.0], [0.5, -0.04], [1.0, -0.002]]
    section = GombocSection("bent", None, (GombocShape(0.0, _points(loop)),))
    with pytest.raises(InvalidGeometry, match="x does not increase"):
        section.base()


def _refused(tmp_path, change, kind: type[HsError] = InvalidDefinition):
    data = _aft()
    change(data)
    with pytest.raises(kind) as caught:
        read_foil(_write(tmp_path, data))
    return caught.value


def test_a_form_the_reader_does_not_know_is_refused_with_the_key_and_the_value(tmp_path):
    def rotation(d):
        d["Elements"][1]["RotationAboutRondure"] = 0.1

    def flags(d):
        d["Elements"][0]["Sweep"]["stationFlags"] = [True, True]

    def stations(d):
        d["Elements"][0]["Rondure"]["tStations"] = [0.0, 0.5, 0.4]

    def first_off(d):
        d["Elements"][0]["Chord"]["stationFlags"] = [False, True, True]

    def section_id(d):
        d["Elements"][0]["SectionID"]["B"] = [1.0, 1.0, 1.0, 1.0, 2.0]

    def chord(d):
        d["Elements"][0]["Chord"]["B"][1] = -0.01

    def tku_count(d):
        d["Elements"][0]["Rondure"]["B"] = d["Elements"][0]["Rondure"]["B"][:3]

    def reflected_name(d):
        d["Elements"][1]["DuplicatedAndReflectedName"] = ""

    def no_shapes(d):
        d["Elements"][0]["Sections"][1]["Shapes"] = []

    def text_value(d):
        d["Elements"][0]["Twist"]["B"][2] = "0.0"

    cases = [
        (rotation, "Elements[1].RotationAboutRondure", 0.1),
        (flags, "Elements[0].Sweep.stationFlags", 2),
        (stations, "Elements[0].Rondure.tStations", [0.0, 0.5, 0.4]),
        (first_off, "Elements[0].Chord.stationFlags", [False, True, True]),
        (section_id, "Elements[0].SectionID.B[4]", 2.0),
        (chord, "Elements[0].Chord.B[1]", -0.01),
        (tku_count, "Elements[0].Rondure.B", 3),
        (reflected_name, "Elements[1].DuplicatedAndReflectedName", ""),
        (no_shapes, "Elements[0].Sections[1].Shapes", []),
        (text_value, "Elements[0].Twist.B[2]", "0.0"),
    ]
    for change, key, value in cases:
        error = _refused(tmp_path, change)
        assert error.data["key"] == key, (key, error.data)
        assert error.data["value"] == value, (key, error.data)
        assert key in error.message and repr(value) in error.message, error.message
        assert error.data["file"] == str(tmp_path / "bad.foil")


def test_the_reader_reads_the_flag(tmp_path):
    # Rule 1 of the POC craft design (6.1): the flag is data of the element. The shape decides
    # where it is accepted (`tests/importers/test_foil_file.py`).
    data = _aft()
    data["Elements"][0]["IsSectionFlipped"] = True
    foil = read_foil(_write(tmp_path, data))
    assert foil.elements[0].section_flipped is True
    assert [e.section_flipped for e in foil.elements[1:]] == [False] * (len(foil.elements) - 1)
    assert read_foil(AFT).elements[0].section_flipped is False
    with pytest.raises(InvalidDefinition, match=r"section_flipped=1 is not True or False"):
        dataclasses.replace(foil.elements[0], section_flipped=1)


@pytest.mark.parametrize("value", ["yes", 1])
def test_a_flag_that_is_not_a_boolean_is_refused(tmp_path, value):
    def change(d):
        d["Elements"][0]["IsSectionFlipped"] = value

    error = _refused(tmp_path, change)
    assert error.data["key"] == "Elements[0].IsSectionFlipped"
    assert error.data["value"] == value and error.data["element"] == "AftStrut"
    assert f"Elements[0].IsSectionFlipped={value!r} is not true or false" in error.message


def test_clamped_bspline_refuses_a_count_that_does_not_fit():
    with pytest.raises(InvalidDefinition, match="5 control values") as caught:
        clamped_bspline(np.zeros(5), [0.0, 1.0], [0.5])
    assert caught.value.data["needed"] == 4
    with pytest.raises(InvalidDefinition, match="increase"):
        clamped_bspline(np.zeros(5), [0.0, 0.6, 0.6], [0.5])
    with pytest.raises(InvalidDefinition, match="outside"):
        clamped_bspline(np.zeros(4), [0.0, 1.0], [1.5])
    assert clamped_bspline([0.0, 1.0], [0.0, 1.0], [0.25], degree=1) == pytest.approx([0.25])
    values = clamped_bspline(np.ones((4, 2)), [0.0, 1.0], [0.1, 0.9])
    assert values.shape == (2, 2) and values == pytest.approx(np.ones((2, 2)))


def test_a_missing_key_at_the_top_is_refused(tmp_path):
    error = _refused(tmp_path, lambda d: d.pop("Elements"), MissingKeys)
    assert error.data["key"] == "Elements" and "Elements" in error.message
    error = _refused(tmp_path, lambda d: d["Elements"][1]["Chord"].pop("B"), MissingKeys)
    assert error.data["key"] == "Elements[1].Chord.B"
    assert error.data["element"] == "AftElevatorStbd"


def test_sections_of_is_read_only(foils):
    foil = foils[AFT.name]
    data = _aft()
    assert foil.sections_of["AftStrut"][1].name == data["Elements"][0]["Sections"][1]["SectionName"]
    assert isinstance(foil.sections_of["AftStrut"], tuple)
    with pytest.raises(TypeError):
        foil.sections_of["x"] = ()  # pyright: ignore[reportIndexIssue]


# Added in the fix wave of stage 1b.


def test_a_path_with_no_file_is_refused_with_the_path(tmp_path):
    from hydrosandbox.errors import InvalidDefinition
    from hydrosandbox.importers.gomboc import read_foil

    missing = tmp_path / "none.foil"
    with pytest.raises(InvalidDefinition, match="there is no file at this path") as error:
        read_foil(missing)
    assert error.value.data["path"] == str(missing)
    assert "test_gomboc.py" in str(error.value.data["site"])


# The cut of placed elements: the oracle of the spline kind (`tests/importers/gomboc_surface.py`;
# from vessels/minipoc/define.py, task 7 of the vessel-file plan, then src until stage 3, Task 9b).

from tests.importers.gomboc_surface import GombocCut, GombocPiece, GombocSurface

POSITIONS = json.loads((ASSETS / "positions.json").read_text())
X_DATUM = POSITIONS["xRefLCB"]  # body x = Gomboc x - xRefLCB, as vessels/minipoc/define.py
Z_DATUM = 0.135  # body z = 0.135 - Gomboc z, as vessels/minipoc/define.py
AFT_ORIGIN = (POSITIONS["XRud"] - X_DATUM, POSITIONS["YRud"], Z_DATUM - POSITIONS["ZRud"])
FRONT_ORIGIN = (POSITIONS["xFoil"] - X_DATUM, -0.372, Z_DATUM - POSITIONS["zFoil"])
"""The y of the front origin is typed: define.py has -0.3719999999999999 (the centre line of
WingIBStbd moved to y = 0); -0.372 moves the sections by 1e-16 m only."""


def _elevator(foils):
    aft = foils[AFT.name]
    element = aft.element("AftElevatorStbd")
    section = aft.sections_of["AftElevatorStbd"][0]
    pieces = (GombocPiece(element, AFT_ORIGIN, True), GombocPiece(element, AFT_ORIGIN))
    return GombocSurface("elevator_stbd", pieces, 1, section)


def _front_foil(foils):
    front = foils[FRONT.name]
    inboard, outboard = front.element("WingIBStbd"), front.element("WingOBStbd")
    stbd = (GombocPiece(inboard, FRONT_ORIGIN), GombocPiece(outboard, FRONT_ORIGIN))
    pieces = tuple(piece.mirrored() for piece in stbd) + stbd
    section = front.sections_of["WingIBStbd"][0]
    return GombocSurface("front_foil", pieces, 1, section, incidence_rad=math.radians(2.0))


def test_a_surface_cut_gives_the_leading_edge_chord_and_twist(foils):
    # A guard of the code move: the values are typed from the vessel that
    # `vessels/minipoc/define.py` gives at commit 2beb7ca (vessels/minipoc/project/vessel.json),
    # elevator_stbd sections 0, 6 and 10 (the port tip, a mid station and the leg) and
    # front_foil section 0 (the port tip, 2 degrees of incidence about the quarter chord).
    elevator = _elevator(foils)
    assert elevator.range_m() == pytest.approx((0.237341, 0.525741), abs=1e-12)
    cut = elevator.cut([0.237341, 0.309441, 0.381541])
    assert isinstance(cut, GombocCut)
    assert cut.le_m == pytest.approx(np.array([
        [-0.763898, 0.237341, 0.414099],
        [-0.7333464068299462, 0.309441, 0.414099],
        [-0.715217, 0.381541, 0.414099],
    ]), abs=1e-12)
    assert cut.chord_m == pytest.approx([0.020638, 0.05118959317005373, 0.069319], abs=1e-12)
    assert cut.twist_rad.tolist() == [0.0, 0.0, 0.0]
    assert cut.lateral == pytest.approx(np.tile([0.0, 1.0, 0.0], (3, 1)), abs=1e-9)

    front = _front_foil(foils)
    tip = front.cut([-0.532])
    assert tip.le_m[0] == pytest.approx([0.09817386300773584, -0.532, 0.42346551233235075],
                                        abs=1e-12)
    assert tip.chord_m[0] == pytest.approx(0.10596, abs=1e-12)
    assert tip.twist_rad[0] == pytest.approx(0.03490658503988659, abs=1e-15)

    # The rule of `points`: leading edge + chord (x c + y u), c turned by the twist about the
    # lateral direction m (right hand), u = c x m. At the front tip m = +y: c = (-cos, 0, sin)
    # and u = (-sin, 0, -cos) (the upper side is up, -z).
    a = math.radians(2.0)
    points = tip.points(np.array([[1.0, 0.0], [0.0, 1.0]]))
    le = tip.le_m[0]
    assert points[0, 0] == pytest.approx(le + 0.10596 * np.array([-math.cos(a), 0, math.sin(a)]))
    assert points[0, 1] == pytest.approx(le + 0.10596 * np.array([-math.sin(a), 0, -math.cos(a)]))


def test_cut_at_t_equals_cut_at_the_span_coordinate_of_that_t(foils):
    front = foils[FRONT.name]
    strut = GombocSurface(
        "strut", (GombocPiece(front.element("StrutStbd"), FRONT_ORIGIN),), 2,
        front.sections_of["StrutStbd"][0],
    )
    t = np.array([0.0, 0.1, 0.37, 0.8, 1.0])
    for surface in (_elevator(foils), _front_foil(foils), strut):
        for index, piece in enumerate(surface.pieces):
            span = leading_edge_body(station(piece.element, t), piece.origin_m, piece.mirror_y)
            at_t = surface.cut_at_t(index, t)
            # The joint of two pieces goes to the first piece: compare inside each piece.
            inside = slice(1, -1) if index else slice(None)
            by_value = surface.cut(span[inside, surface.axis])
            assert by_value.le_m == pytest.approx(at_t.le_m[inside], abs=1e-12)
            assert by_value.chord_m == pytest.approx(at_t.chord_m[inside], abs=1e-12)
            assert by_value.twist_rad == pytest.approx(at_t.twist_rad[inside], abs=1e-15)
            assert by_value.lateral == pytest.approx(at_t.lateral[inside], abs=1e-9)
            assert at_t.twist_rad.tolist() == [surface.incidence_rad] * t.size
    with pytest.raises(InvalidDefinition, match="outside"):
        strut.cut_at_t(0, [1.5])
    with pytest.raises(InvalidDefinition, match="piece 1"):
        strut.cut_at_t(1, [0.5])
    with pytest.raises(InvalidDefinition, match="no element at the span coordinate") as caught:
        strut.cut([10.0])
    assert caught.value.data["element"] == ["StrutStbd"] and caught.value.data["value"] == 10.0


def test_mid_distance_is_zero_on_a_prism_and_not_zero_on_a_tapered_segment(foils):
    # The front foil is a prism over each element (one chord, one twist, a straight leading
    # edge): the mean of two sections is the section at the middle. The elevator chord changes
    # along the span: the mean of the two tips is not the section at the middle.
    front = _front_foil(foils)
    assert front.mid_distance(np.array([0.0, 0.2])) == pytest.approx([0.0], abs=1e-9)
    elevator = _elevator(foils)
    gap = elevator.mid_distance(np.array([0.237341, 0.381541, 0.525741]))
    assert gap.shape == (2,) and gap[0] == pytest.approx(gap[1], abs=1e-12) and gap[0] > 1e-3


def test_mirrored_surface_and_piece(foils):
    elevator = _elevator(foils)
    port = elevator.mirrored("elevator_port")
    assert port.name == "elevator_port" and port.axis == 1
    assert [p.mirror_y for p in port.pieces] == [False, True]
    assert port.pieces[0].origin_m == (AFT_ORIGIN[0], -AFT_ORIGIN[1], AFT_ORIGIN[2])
    assert port.range_m() == pytest.approx((-0.525741, -0.237341), abs=1e-12)
    a, b = elevator.cut([0.3]), port.cut([-0.3])
    assert b.le_m[0] == pytest.approx(a.le_m[0] * np.array([1.0, -1.0, 1.0]), abs=1e-12)
    assert b.chord_m == pytest.approx(a.chord_m, abs=1e-12)
    for axis in (0, 1.0, True):
        with pytest.raises(InvalidDefinition, match="axis"):
            GombocSurface("bad", elevator.pieces, axis, elevator.section)  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidDefinition, match="no piece"):
        GombocSurface("bad", (), 1, elevator.section)


def test_a_file_with_an_empty_name_takes_the_name_of_the_file(tmp_path):
    data = _aft()
    data["Name"] = ""
    path = tmp_path / "aft_260706.foil"
    path.write_text(json.dumps(data))
    assert read_foil(path).name == "aft_260706"
    data["Name"] = None
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidDefinition, match="Name"):
        read_foil(path)


# The checks of the cut (ruling V16 of the vessel-file plan): a file of a person goes through it.


def _folded_element(tmp_path):
    """The aft elevator with a path that goes out in y, back in, and out again."""
    data = _aft()
    (element,) = [e for e in data["Elements"] if e["Name"] == "AftElevatorStbd"]
    element["Rondure"]["B"] = [[0.0, -0.3454], [-0.2, -0.3454], [0.05, -0.3454], [-0.1442, -0.3454]]
    foil = read_foil(_write(tmp_path, data))
    return foil.element("AftElevatorStbd"), foil.sections_of["AftElevatorStbd"][2]


def test_cut_refuses_a_value_at_two_places_of_a_path(tmp_path):
    element, section = _folded_element(tmp_path)
    surface = GombocSurface("folded", (GombocPiece(element, (0.0, 0.0, 0.0)),), 1, section)
    t = np.linspace(0.0, 1.0, 2001)
    y = leading_edge_body(station(element, t), (0.0, 0.0, 0.0))[:, 1]
    turn = int(np.argmax(y[: y.size // 2]))  # the turn back, near t = 0.3
    low = turn + int(np.argmin(y[turn:]))  # the turn out again, near t = 0.7
    twice = 0.5 * (y[turn] + y[low])  # on the way out, back and out again
    assert np.sum(np.diff(np.sign(y - twice)) != 0) == 3
    for call in (lambda: surface.cut([twice]), lambda: surface.t_of(0, [twice])):
        with pytest.raises(InvalidDefinition, match="two places") as caught:
            call()
        assert caught.value.data["element"] == "AftElevatorStbd"
        assert caught.value.data["value"] == twice
    # A value that the path reaches one time is cut: the residual is round-off.
    once = y[-1] - 1e-4
    assert np.sum(np.diff(np.sign(y - once)) != 0) == 1
    (found,) = surface.t_of(0, [once])
    assert leading_edge_body(station(element, [found]), (0.0, 0.0, 0.0))[0, 1] == pytest.approx(
        once, abs=1e-12)
    with pytest.raises(InvalidDefinition, match="not reached") as caught:
        surface.t_of(0, [y.max() + 0.01])
    assert caught.value.data["element"] == "AftElevatorStbd"


def test_cut_refuses_a_value_on_two_overlapping_pieces(foils):
    aft = foils[AFT.name]
    element = aft.element("AftElevatorStbd")
    pieces = (GombocPiece(element, (0.0, 0.0, 0.0)), GombocPiece(element, (0.0, 0.1, 0.0)))
    surface = GombocSurface("overlap", pieces, 1, aft.sections_of["AftElevatorStbd"][2])
    with pytest.raises(InvalidDefinition, match="two places") as caught:
        surface.cut([0.12])  # on the first piece (0 to 0.1442) and on the second (0.1 to 0.2442)
    assert caught.value.data["value"] == 0.12
    assert surface.cut([0.05, 0.2]).le_m[:, 1] == pytest.approx([0.05, 0.2], abs=1e-12)


def test_a_piece_and_an_incidence_are_checked(foils):
    aft = foils[AFT.name]
    element, section = aft.element("AftElevatorStbd"), aft.sections_of["AftElevatorStbd"][2]
    with pytest.raises(InvalidDefinition, match="origin_m"):
        GombocPiece(element, (0.0, 0.0))  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidDefinition, match="origin_m"):
        GombocPiece(element, (0.0, math.nan, 0.0))
    with pytest.raises(InvalidDefinition, match="mirror_y"):
        GombocPiece(element, (0.0, 0.0, 0.0), 1)  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidDefinition, match="element"):
        GombocPiece("AftElevatorStbd", (0.0, 0.0, 0.0))  # pyright: ignore[reportArgumentType]
    assert GombocPiece(element, (1, 2, 3)).origin_m == (1.0, 2.0, 3.0)
    piece = GombocPiece(element, (0.0, 0.0, 0.0))
    with pytest.raises(LooksLikeDegrees):
        GombocSurface("bad", (piece,), 1, section, incidence_rad=2.0)
    with pytest.raises(InvalidDefinition, match="incidence_rad"):
        GombocSurface("bad", (piece,), 1, section, incidence_rad=math.nan)


def test_a_descending_surface_turns_its_lateral_direction(foils):
    # A part listed toward the smaller span coordinate (a strut from the foot to the top, a foil
    # from starboard to port): the lateral direction follows the rows, so u = c x m turns.
    aft = foils[AFT.name]
    element, section = aft.element("AftStrut"), aft.sections_of["AftStrut"][1]
    up = GombocSurface("strut", (GombocPiece(element, (0.0, 0.0, 0.0)),), 2, section)
    down = GombocSurface("strut", up.pieces, 2, section, descending=True)
    a, b = up.cut([0.1]), down.cut([0.1])
    assert a.lateral[0] == pytest.approx([0.0, 0.0, 1.0], abs=1e-9)
    assert b.lateral[0] == pytest.approx([0.0, 0.0, -1.0], abs=1e-9)
    assert b.le_m == pytest.approx(a.le_m, abs=0.0)
    assert down.mirrored("other").descending


def test_with_values_keeps_the_quarter_chord_points(foils):
    cut = _elevator(foils).cut([0.3, 0.45])
    other = cut.with_values([0.05, 0.04], [0.0, math.radians(4.0)])
    quarter = cut.points([[0.25, 0.0]])[:, 0]
    assert other.points([[0.25, 0.0]])[:, 0] == pytest.approx(quarter, abs=1e-15)
    assert other.chord_m.tolist() == [0.05, 0.04]
    assert other.le_m[0] == pytest.approx(quarter[0] + 0.0125 * np.array([1.0, 0.0, 0.0]))
