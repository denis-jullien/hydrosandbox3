# tests/importers/test_gomboc.py
# The reader of Gomboc `.foil` files, against the old reader of fcs-sandbox2.
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

from hydrosandbox.errors import InvalidDefinition, MissingKeys, UnknownKeys
from hydrosandbox.importers.gomboc import (
    GombocStations,
    clamped_bspline,
    leading_edge_body,
    read_foil,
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
            st = element.station(t)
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
        st = element.station(np.linspace(0.0, 1.0, 25))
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
            used = set(element.station(np.linspace(0.0, 1.0, 25)).section_id.tolist())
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
    st = strut.station([0.0, 1.0])
    assert isinstance(st, GombocStations)
    # file axes: the rudder runs down (z < 0) from the origin, in the plane y = 0
    assert st.quarter_chord_yz == pytest.approx(np.array([[0.0, 0.0], [0.0, -0.3454]]), abs=1e-12)
    assert st.chord_m == pytest.approx([0.09306, 0.05], abs=1e-6)
    assert st.sweep_m[0] == pytest.approx(-0.00181, abs=1e-5)
    assert st.section_id.dtype == np.int64
    for name in ("t", "quarter_chord_yz", "chord_m", "sweep_m", "twist_rad", "section_id"):
        assert not getattr(st, name).flags.writeable, name
    assert np.asarray(strut.station(0.5).chord_m).shape == (1,)
    with pytest.raises(dataclasses.FrozenInstanceError):
        strut.name = "x"  # pyright: ignore[reportAttributeAccessIssue]


def test_station_t_outside_the_rondure_is_refused(foils):
    strut = foils[AFT.name].element("AftStrut")
    with pytest.raises(InvalidDefinition, match="AftStrut") as caught:
        strut.station([0.5, 1.2])
    assert caught.value.data["value"] == 1.2
    with pytest.raises(InvalidDefinition, match="not finite"):
        strut.station([float("nan")])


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
    assert element.station([0.0]).section_id.tolist() == [1]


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

    def flipped(d):
        d["Elements"][0]["IsSectionFlipped"] = True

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
        (flipped, "Elements[0].IsSectionFlipped", True),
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
