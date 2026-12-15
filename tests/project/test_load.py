"""`hs.load` of a craft file, `hs.Params` and the record of the given axes of `hs.Craft` (stage 3,
Task 9; design 7.1, 7.4; ruling W9). Each craft file of these tests is small and typed, written to
a temporary folder."""

import dataclasses
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.definition.craft import axes_given
from hydrosandbox.importers.foil_file import FoilSource
from hydrosandbox.project.load import MODULE_PREFIX

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "vessels" / "minipoc" / "assets"

HEAD = """\
import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")


def wing(span_m):
    return hs.Foil("wing", sections=(hs.Section((0.0, -span_m, 0.45), 0.10, AF),
                                     hs.Section((0.0, span_m, 0.45), 0.10, AF)))


BODY = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.6, 0.7))
"""

CRAFT = """
def craft(p):
    span_m = p.number("span_m", 0.4, low=0.2, high=0.6)
    return hs.Craft("small", [wing(span_m)], body=BODY, axes=hs.Axes.BODY)
"""

SOLVE = """
def solve(p):
    speed_ms = p.number("speed_ms", 6.0, low=4.0, high=8.0)
    return hs.Solve(dt_s=0.005, reference_speed_ms=speed_ms, speed_range_ms=(4.5, 8.0))
"""


def write(folder: Path, text: str, name: str = "small.py") -> Path:
    """`text` (a craft file) in `folder/name`."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(textwrap.dedent(text))
    return path


# What hs.load gives


def test_load_gives_the_craft_the_solve_and_the_parameters(tmp_path):
    path = write(tmp_path, HEAD + CRAFT + SOLVE)
    loaded = hs.load(path)
    assert isinstance(loaded, hs.Loaded)
    assert loaded.craft.name == "small" and loaded.craft.part_names() == ("wing",)
    assert loaded.craft.part("wing", hs.Foil).sections[1].le_m == (0.0, 0.4, 0.45)
    assert isinstance(loaded.solve, hs.Solve) and loaded.solve.reference_speed_ms == 6.0
    assert loaded.params == (hs.Parameter("span_m", 0.4, 0.2, 0.6, 0.4),
                             hs.Parameter("speed_ms", 6.0, 4.0, 8.0, 6.0))
    # The line of the craft file that asked for each parameter, and that made the craft.
    assert loaded.params[0].declared_at == f"{path}:{(HEAD + CRAFT).count(chr(10)) - 1}"
    assert loaded.craft.declared_at == f"{path}:{(HEAD + CRAFT).count(chr(10))}"
    with pytest.raises(dataclasses.FrozenInstanceError):
        loaded.solve = None  # type: ignore[misc]


def test_a_file_with_no_solve_gives_none_and_a_relative_path_is_from_the_current_folder(
        tmp_path, monkeypatch):
    write(tmp_path, HEAD + CRAFT)
    monkeypatch.chdir(tmp_path)
    loaded = hs.load("small.py")
    assert loaded.solve is None
    assert [each.name for each in loaded.params] == ["span_m"]


def test_two_loads_of_one_file_give_equal_ids(tmp_path):
    path = write(tmp_path, HEAD + CRAFT + SOLVE)
    one, two = hs.load(path), hs.load(path)
    assert one.craft is not two.craft
    assert one.craft.id == two.craft.id and one.craft.ids == two.craft.ids
    assert one.solve is not None and two.solve is not None
    assert (one.solve.mesh_id, one.solve.flow_id, one.solve.viscous_id) == (
        two.solve.mesh_id, two.solve.flow_id, two.solve.viscous_id)
    assert one.params == two.params


def test_a_relative_path_of_the_file_is_read_from_the_folder_of_the_craft_file(tmp_path,
                                                                              monkeypatch):
    folder = tmp_path / "boat"
    (folder / "assets").mkdir(parents=True)
    shutil.copy(ASSETS / "aft_251017_v5_5cm.foil", folder / "assets" / "aft.foil")
    shutil.copy(ASSETS / "minipoc_propeller_cfd_curves.csv", folder / "assets" / "curves.csv")
    path = write(folder, """\
        import hydrosandbox as hs


        def craft(p):
            aft = hs.FoilFile("assets/aft.foil", at_m=(0.0, 0.0, 0.0))
            curve = hs.OpenWater.read("assets/curves.csv")
            prop = hs.Propeller("prop", (-0.5, 0.0, -0.3), 0.1, limits_revps=(0, 120),
                                open_water=curve)
            return hs.Craft("aft", [aft.strut("rudder", "AftStrut"), prop],
                            body=hs.Body(10.0, (0.0, 0.0, 0.0), gyradius_m=(1, 1, 1)),
                            axes=hs.Axes("+x", "-y", "-z"))
        """)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # no assets folder here
    loaded = hs.load(path)
    rudder = loaded.craft.part("rudder", hs.Strut)
    assert isinstance(rudder.source, FoilSource) and rudder.source.path == "assets/aft.foil"
    assert rudder.source.located == str(folder / "assets" / "aft.foil")
    assert loaded.craft.part("prop", hs.Propeller).open_water == hs.OpenWater.read(
        folder / "assets" / "curves.csv")
    assert rudder.declared_at.startswith(f"{path}:")
    # The same file imported as a plain script from here would not find its assets: the folder
    # comes from the file that runs, not from the current folder.
    assert not (elsewhere / "assets").exists()


# No side effect


def test_load_leaves_sys_modules_sys_path_and_the_folder_as_they_were(tmp_path):
    path = write(tmp_path, HEAD + CRAFT + SOLVE)
    modules, search, folder = set(sys.modules), list(sys.path), os.getcwd()
    hs.load(path)
    assert set(sys.modules) == modules
    assert sys.path == search and os.getcwd() == folder
    assert not any(name.startswith(MODULE_PREFIX) for name in sys.modules)


def test_a_dataclass_of_the_craft_file_works_while_the_file_runs(tmp_path):
    # The module of the craft file is in sys.modules while the file runs (a dataclass reads it),
    # and only then.
    path = write(tmp_path, HEAD + """
        import dataclasses
        import sys


        @dataclasses.dataclass(frozen=True)
        class Size:
            span_m: float


        def craft(p):
            assert __name__ in sys.modules and __name__.startswith("hs_craft_file")
            return hs.Craft("small", [wing(Size(0.4).span_m)], body=BODY, axes=hs.Axes.BODY)
        """.replace("\n        ", "\n"))
    assert hs.load(path).craft.part("wing", hs.Foil).sections[0].le_m == (0.0, -0.4, 0.45)
    assert not any(name.startswith(MODULE_PREFIX) for name in sys.modules)


def test_import_of_the_package_loads_no_craft_file():
    code = ("import sys, hydrosandbox\n"
            f"assert not any(name.startswith({MODULE_PREFIX!r}) for name in sys.modules)\n"
            "assert 'vessels' not in sys.modules\n")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


# Refusals


@pytest.mark.parametrize(("text", "words"), [
    (HEAD, "has no function `craft`"),
    (HEAD + "craft = 3\n", "`craft` is a int, not a function"),
    (HEAD + "made = hs.Craft('small', [wing(0.4)], body=BODY, axes=hs.Axes.BODY)\n" + CRAFT,
     (r"a craft is made only by `craft\(p: hs.Params\) -> hs.Craft`: the module holds an "
      r"hs.Craft value at its top \(made\)")),
    (HEAD + "def craft(p):\n    return wing(0.4)\n", r"craft\(p\) gives a Foil, not an hs.Craft"),
    (HEAD + CRAFT + "def solve(p):\n    return 6.0\n", r"solve\(p\) gives a float"),
    (HEAD + CRAFT + "solve = 6.0\n", "`solve` is a float, not a function"),
])
def test_load_refuses_a_file_that_does_not_give_one_craft_and_a_solve(tmp_path, text, words):
    path = write(tmp_path, text)
    with pytest.raises(hs.InvalidDefinition, match=words) as caught:
        hs.load(path)
    assert str(path) in caught.value.message and caught.value.data["file"] == str(path)


def test_load_refuses_a_craft_made_with_the_default_axes_and_takes_the_body_axes_given(tmp_path):
    # Ruling W9: a craft file must say in which axes it is written.
    path = write(tmp_path, HEAD + """
def craft(p):
    return hs.Craft("small", [wing(0.4)], body=BODY)
""")
    with pytest.raises(hs.InvalidDefinition, match="has the default axes") as caught:
        hs.load(path)
    assert caught.value.data["field"] == "axes" and str(path) in caught.value.message
    given = write(tmp_path, HEAD + CRAFT, "given.py")  # axes=hs.Axes.BODY
    assert hs.load(given).craft.axes == hs.Axes.BODY


def test_with_parts_keeps_the_default_axes_so_load_still_refuses_the_craft(tmp_path):
    # Ruling W9 after `Craft.with_parts` (final review of the ROS node, Minor 1): the craft with
    # more parts keeps the record of the given axes of the craft that it comes from.
    path = write(tmp_path, HEAD + """
def craft(p):
    return hs.Craft("small", [wing(0.4)], body=BODY).with_parts(hs.Vn300("imu", (0.0, 0.0, 0.0)))
""")
    with pytest.raises(hs.InvalidDefinition, match="has the default axes") as caught:
        hs.load(path)
    assert caught.value.data["field"] == "axes"
    given = write(tmp_path, HEAD + """
def craft(p):
    return hs.Craft("small", [wing(0.4)], body=BODY, axes=hs.Axes.BODY).with_parts(
        hs.Vn300("imu", (0.0, 0.0, 0.0)))
""", "given.py")
    assert hs.load(given).craft.part_names() == ("wing", "imu")


def test_load_takes_values_of_the_parameters_from_outside_the_file(tmp_path):
    # Stage 4 (ruling Y12): a mapping, a set by name and the set in use of the params file give
    # values (the stage 3 refusals of these are deleted; tests/project/test_params.py has the
    # rest).
    path = write(tmp_path, HEAD + CRAFT)
    assert hs.load(path, params={}).params == hs.load(path).params  # empty: the written values
    given = hs.load(path, params={"span_m": 0.5})
    assert given.params == (hs.Parameter("span_m", 0.5, 0.2, 0.6, 0.4),)
    assert given.craft.part("wing", hs.Foil).sections[1].le_m == (0.0, 0.5, 0.45)
    (tmp_path / "small.params.json").write_text('{"use": "ballast", "sets": {"ballast": '
                                                '{"span_m": 0.3}}}')
    assert [each.value for each in hs.load(path).params] == [0.3]
    assert hs.load(path, params="ballast").set_name == "ballast"
    # Design 7.4: an empty mapping gives the values written in the file; it does not read the
    # params file.
    assert hs.load(path, params={}).params == (hs.Parameter("span_m", 0.4, 0.2, 0.6, 0.4),)


def test_a_missing_reference_file_refuses_the_whole_craft_with_the_line(tmp_path):
    # The rule of the Task 7 review for Task 9: hs.Reference refuses a missing file when it is
    # made, so hs.load refuses the craft, with the line of the craft file.
    path = write(tmp_path, HEAD + """
def craft(p):
    hull = hs.Reference("assets/none.stl", measure=False)
    return hs.Craft("small", [wing(0.4)], body=BODY, axes=hs.Axes.BODY, references=[hull])
""")
    with pytest.raises(hs.InvalidDefinition, match="there is no file at 'assets/none.stl' .*: put "
                       "the file at that path, or remove the reference from the craft file") as caught:
        hs.load(path)
    assert caught.value.message.startswith(f"craft file {path}, line 14: ")
    assert caught.value.data["located"] == str(tmp_path / "assets" / "none.stl")


def test_load_refuses_a_path_that_is_not_a_file(tmp_path):
    with pytest.raises(hs.InvalidDefinition, match="there is no file"):
        hs.load(tmp_path / "none.py")
    with pytest.raises(hs.InvalidDefinition, match="there is no file"):
        hs.load(tmp_path)


def test_load_refuses_a_file_whose_name_does_not_end_with_py_for_each_form_of_params(tmp_path):
    # Ruling Y29: one rule of hs.load itself, the same for each form of params (no word about a
    # params file that the caller did not ask for).
    path = write(tmp_path, HEAD + CRAFT + SOLVE, name="boat.txt")
    for params in ({}, None, "x"):
        with pytest.raises(hs.InvalidDefinition) as caught:
            hs.load(path, params=params)
        message = caught.value.message
        assert "a craft file is a Python file: its name ends with .py" in message, params
        assert "boat.txt" in message and "params file" not in message, params
        assert caught.value.data["field"] == "path"


# Errors of the file, with its line


def test_a_syntax_error_comes_back_with_the_line(tmp_path):
    path = write(tmp_path, HEAD + "def craft(p)\n    return 1\n")
    with pytest.raises(hs.InvalidDefinition) as caught:
        hs.load(path)
    line = HEAD.count("\n") + 1
    assert caught.value.message.startswith(f"craft file {path}, line {line}: SyntaxError")
    assert caught.value.data["line"] == line and caught.value.data["error"] == "SyntaxError"


def test_an_error_at_import_and_an_error_in_craft_come_back_with_the_line(tmp_path):
    path = write(tmp_path, HEAD + "SPAN = 1 / 0\n" + CRAFT)
    with pytest.raises(hs.InvalidDefinition, match=r"line 12: ZeroDivisionError: division by"):
        hs.load(path)
    # In a helper function of the file: the deepest line of the file.
    path = write(tmp_path, HEAD + """
def half(span_m):
    return span_m / 0

def craft(p):
    return hs.Craft("small", [wing(half(0.4))], body=BODY, axes=hs.Axes.BODY)
""", "helper.py")
    with pytest.raises(hs.InvalidDefinition) as caught:
        hs.load(path)
    assert caught.value.data == {"file": str(path), "line": 14, "error": "ZeroDivisionError"}
    assert isinstance(caught.value.__cause__, ZeroDivisionError)


def test_an_hs_error_keeps_its_class_and_gets_the_file_and_the_line(tmp_path):
    path = write(tmp_path, HEAD + """
def craft(p):
    p.number("span_m", 0.4, low=0.2, high=0.6)
    span_m = p.number("span_m", 0.5, low=0.2, high=0.6)
    return hs.Craft("small", [wing(span_m)], body=BODY, axes=hs.Axes.BODY)
""")
    with pytest.raises(hs.DuplicateName) as caught:
        hs.load(path)
    error = caught.value
    assert error.message.startswith(f"craft file {path}, line 15: parameter 'span_m': the name is "
                                    f"given two times, at {path}:14 and at {path}:15")
    assert error.data["file"] == str(path) and error.data["line"] == 15
    assert error.data["name"] == "span_m"


# Parameters


def test_a_number_is_the_written_value_checked_and_recorded():
    p = hs.Params()
    assert p.number("mass_kg", 55, low=45, high=75) == 55.0
    assert type(p.number("incidence_deg", 2, low=-5, high=5)) is float
    assert p.records == (hs.Parameter("mass_kg", 55.0, 45.0, 75.0, 55.0),
                         hs.Parameter("incidence_deg", 2.0, -5.0, 5.0, 2.0))
    assert p.number("edge", 45.0, low=45.0, high=75.0) == 45.0  # the ends are inside
    assert repr(p) == "Params(mass_kg, incidence_deg, edge)"


def test_a_number_outside_its_range_or_given_two_times_is_refused():
    p = hs.Params()
    with pytest.raises(hs.InvalidDefinition, match=r"parameter 'mass_kg': value 80 is outside its "
                                                    r"range 45 to 75") as caught:
        p.number("mass_kg", 80, low=45, high=75)
    assert caught.value.data["low"] == 45.0 and caught.value.data["high"] == 75.0
    with pytest.raises(hs.InvalidDefinition, match="value 44.9 is outside"):
        p.number("mass_kg", 44.9, low=45, high=75)
    with pytest.raises(hs.InvalidDefinition, match=r"low, high"):
        p.number("mass_kg", 50, low=75, high=45)
    with pytest.raises(hs.InvalidDefinition, match="is a bool"):
        p.number("mass_kg", True, low=0, high=2)
    assert p.records == ()  # a refused number is not recorded
    p.number("mass_kg", 55.54, low=45, high=75)
    with pytest.raises(hs.DuplicateName, match="the name is given two times"):
        p.number("mass_kg", 55.54, low=45, high=75)


def test_craft_and_solve_share_the_names_of_the_parameters(tmp_path):
    # One Params for the two functions: a name in craft and in solve is given two times.
    path = write(tmp_path, HEAD + CRAFT + """
def solve(p):
    p.number("span_m", 0.4, low=0.2, high=0.6)
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0))
""")
    with pytest.raises(hs.DuplicateName, match="'span_m': the name is given two times"):
        hs.load(path)


# The record of the axes of hs.Craft (W9)


def test_the_craft_records_whether_axes_were_given():
    foil = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, hs.Airfoil.naca4("0012")),
                                     hs.Section((0.0, 0.4, 0.45), 0.10, hs.Airfoil.naca4("0012"))))
    body = hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=(0.5, 0.6, 0.7))
    default = hs.Craft("small", [foil], body=body)
    given = hs.Craft("small", [foil], body=body, axes=hs.Axes.BODY)
    assert not axes_given(default) and axes_given(given)
    assert default.axes == given.axes == hs.Axes.BODY
    # Not in an id or a document: the two crafts are one craft (but for the line that made each).
    assert default.id == given.id and hs.compare(default, given) == []
    assert hs.to_document(default).keys() == hs.to_document(given).keys()
    assert axes_given(hs.from_document(hs.to_document(default)))  # a document gives its axes
