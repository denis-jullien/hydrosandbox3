"""The params file of a craft file and `hs.load` with a set or a mapping (design 7.4; stage 4,
Task 6; ruling Y12 of the stage 4 plan). One test or more for each sentence of Y12. The craft
files are small and typed, in a temporary folder, but the MiniPOC tests: they need `hs.load`
only (ids, no mesh)."""

import json
import math
import os
import shutil
import textwrap
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.project import params as params_module
from hydrosandbox.project.params import SUFFIX, params_path
from tests.baseline import crafts

ROOT = Path(__file__).resolve().parents[2]
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.py"

CRAFT = """\
import math

import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")


def craft(p):
    mass_kg = p.number("mass_kg", 55.0, low=45, high=75)
    incidence_deg = p.number("incidence_deg", 2, low=-5, high=5)
    twist_rad = math.radians(incidence_deg)
    wing = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, AF, twist_rad),
                                     hs.Section((0.0, 0.4, 0.45), 0.10, AF, twist_rad)))
    body = hs.Body(mass_kg=mass_kg, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.6, 0.7))
    return hs.Craft("small", [wing], body=body, axes=hs.Axes.BODY)


def solve(p):
    speed_ms = p.number("speed_ms", 6.0, low=4.0, high=8.0)
    return hs.Solve(dt_s=0.005, reference_speed_ms=speed_ms, speed_range_ms=(4.5, 8.0))
"""

SETS = {"use": "ballast",
        "sets": {"ballast": {"mass_kg": 70}, "light": {"mass_kg": 50.0, "incidence_deg": 2.5}}}


def craft_file(folder: Path, sets: object = None) -> Path:
    """The craft file `small.py` in `folder`; with `sets`, the params file `small.params.json`
    beside it (a dict as JSON, a text as it is)."""
    path = folder / "small.py"
    path.write_text(CRAFT)
    if sets is not None:
        text = sets if isinstance(sets, str) else json.dumps(sets)
        (folder / f"small{SUFFIX}").write_text(text)
    return path


def values(loaded: hs.Loaded) -> dict[str, float]:
    return {each.name: each.value for each in loaded.params}


WRITTEN = {"mass_kg": 55.0, "incidence_deg": 2.0, "speed_ms": 6.0}


# Y12: hs.load(path) takes the set in use when the file exists (null: the written values).


def test_the_set_in_use_gives_its_values_and_the_rest_are_written(tmp_path):
    loaded = hs.load(craft_file(tmp_path, SETS))
    assert values(loaded) == {**WRITTEN, "mass_kg": 70.0}
    assert loaded.craft.body.mass_kg == 70.0
    assert loaded.set_name == "ballast"
    # Each parameter keeps the value that the craft got and the written value.
    mass = loaded.params[0]
    assert (mass.value, mass.written) == (70.0, 55.0)
    assert loaded.params[1] == hs.Parameter("incidence_deg", 2.0, -5.0, 5.0, 2.0)


def test_use_null_and_no_file_give_the_written_values(tmp_path):
    path = craft_file(tmp_path)
    for loaded in (hs.load(path), hs.load(craft_file(tmp_path, {**SETS, "use": None}))):
        assert values(loaded) == WRITTEN and loaded.set_name is None
        assert all(each.value == each.written for each in loaded.params)


def test_loaded_path_is_the_resolved_craft_file(tmp_path, monkeypatch):
    path = craft_file(tmp_path)
    monkeypatch.chdir(tmp_path)
    loaded = hs.load("small.py")
    assert loaded.path == path.resolve() and loaded.path.is_absolute()
    assert params_path(loaded.path) == tmp_path.resolve() / "small.params.json"


# params="<set name>" takes a set by name.


def test_a_set_by_name(tmp_path):
    loaded = hs.load(craft_file(tmp_path, SETS), params="light")
    assert values(loaded) == {**WRITTEN, "mass_kg": 50.0, "incidence_deg": 2.5}
    assert loaded.set_name == "light"
    twist = loaded.craft.part("wing", hs.Foil).sections[0].twist_rad
    assert twist == math.radians(2.5)


# A mapping gives values; an empty mapping gives the written values and reads no file.


def test_a_mapping_and_an_empty_mapping_read_no_file(tmp_path):
    path = craft_file(tmp_path, "{ this is not JSON")  # a broken file beside them
    loaded = hs.load(path, params={"mass_kg": 60.0})
    assert values(loaded) == {**WRITTEN, "mass_kg": 60.0} and loaded.set_name is None
    written = hs.load(path, params={})
    assert values(written) == WRITTEN and written.set_name is None
    with pytest.raises(hs.InvalidDefinition, match="it is not JSON"):
        hs.load(path)  # the default reads it


def test_the_whole_mapping_of_the_values_of_a_set_gives_the_craft_of_the_set(tmp_path):
    # The form that hs.sensitivity (Task 9) uses: all values as one mapping, one moved.
    path = craft_file(tmp_path, SETS)
    in_use = hs.load(path)
    again = hs.load(path, params=values(in_use))
    assert again.craft.ids == in_use.craft.ids and again.craft.id == in_use.craft.id
    assert again.params == in_use.params and again.set_name is None


# A value from outside outside low..high is refused with the parameter, the value and the range.


def test_a_value_from_outside_outside_its_range_is_refused(tmp_path):
    path = craft_file(tmp_path, {"use": "heavy", "sets": {"heavy": {"mass_kg": 80}}})
    with pytest.raises(hs.InvalidDefinition) as caught:
        hs.load(path)
    error = caught.value
    assert error.message.startswith(f"craft file {path}, line 9: parameter 'mass_kg': value 80 "
                                    "from the set 'heavy' of the params file "
                                    f"{tmp_path / 'small.params.json'} is outside its range 45 "
                                    "to 75 (the craft file writes 55)")
    assert error.data["value"] == 80.0 and (error.data["low"], error.data["high"]) == (45.0, 75.0)
    assert error.data["file"] == str(path)
    with pytest.raises(hs.InvalidDefinition, match=r"value 5.5 from params= of hs.load is outside "
                                                    r"its range -5 to 5 \(the craft file writes 2\)"
                       ) as caught:
        hs.load(path, params={"incidence_deg": 5.5})
    assert caught.value.message.startswith(f"craft file {path}, line 10: ")


# A set or a mapping that names a parameter that the file does not ask is refused with the names
# that exist.


def test_an_unknown_parameter_is_refused_with_the_names_that_exist(tmp_path):
    path = craft_file(tmp_path, {"use": "typo", "sets": {"typo": {"mass_kgs": 60}}})
    with pytest.raises(hs.UnknownKeys) as caught:
        hs.load(path)
    error = caught.value
    assert error.message == (
        f"craft file {path}: the set 'typo' of the params file {tmp_path / 'small.params.json'} "
        "names the parameter(s) 'mass_kgs' (did you mean 'mass_kg'?) that craft(p) and solve(p) "
        "do not ask; the parameters of the craft file are 'mass_kg', 'incidence_deg', "
        "'speed_ms'")
    assert error.data["known"] == ["mass_kg", "incidence_deg", "speed_ms"]
    assert error.data["unknown"] == ["mass_kgs"]
    with pytest.raises(hs.UnknownKeys, match=r"params= of hs.load names the parameter\(s\) 'span_m'"):
        hs.load(path, params={"span_m": 0.4})
    # A name that solve(p) asks is known.
    assert values(hs.load(path, params={"speed_ms": 7.0}))["speed_ms"] == 7.0


def test_only_the_set_in_use_is_checked_against_the_asks(tmp_path):
    path = craft_file(tmp_path, {"use": "good", "sets": {"good": {"mass_kg": 60},
                                                          "other": {"span_m": 0.5}}})
    assert hs.load(path).set_name == "good"
    with pytest.raises(hs.UnknownKeys, match="'span_m'"):
        hs.load(path, params="other")


# A parameter that a set does not name takes its written value: the first test. The refusals of
# a set name and of the file.


def test_an_unknown_set_is_refused_with_the_sets(tmp_path):
    path = craft_file(tmp_path, SETS)
    with pytest.raises(hs.UnknownKeys) as caught:
        hs.load(path, params="balast")
    error = caught.value
    assert error.message.startswith(
        f"hs.load: params='balast' is not a set of the params file "
        f"{tmp_path / 'small.params.json'} of the craft file {path}; the sets are 'ballast', "
        "'light', declared at ")
    assert error.data["known"] == ["ballast", "light"] and error.data["nearest"] == ["ballast"]


def test_a_set_name_with_no_file_is_refused(tmp_path):
    path = craft_file(tmp_path)
    with pytest.raises(hs.InvalidDefinition, match=(
            rf"params='light' names a set, and there is no params file "
            rf"{tmp_path / 'small.params.json'} beside the craft file {path}")):
        hs.load(path, params="light")
    with pytest.raises(hs.InvalidDefinition, match=r"params=3 is a int; give None"):
        hs.load(path, params=3)  # type: ignore[arg-type]


def test_a_use_that_is_not_a_set_is_refused(tmp_path):
    path = craft_file(tmp_path, {**SETS, "use": "heavy"})
    for given in (None, "light"):  # the form of the whole file is checked
        with pytest.raises(hs.InvalidDefinition) as caught:
            hs.load(path, params=given)
        assert caught.value.message == (
            f"params file {tmp_path / 'small.params.json'}: use='heavy' is not a set; the sets "
            "are 'ballast', 'light'; give one of them or null")


@pytest.mark.parametrize(("text", "words"), [
    ("{ not JSON", "it is not JSON: Expecting property name"),
    ("", "it is not JSON: Expecting value"),
    ("[1, 2]", "it is a JSON list, give an object"),
    ('{"use": null}', r"its keys are \['use'\]; give the keys"),
    ('{"use": null, "sets": {}, "note": 1}', r"its keys are \['note', 'sets', 'use'\]"),
    ('{"use": null, "sets": []}', "sets is a list, give a mapping"),
    ('{"use": null, "sets": {"a": 3}}', "set 'a' is a int, give a mapping"),
    ('{"use": null, "sets": {"": {}}}', "the set name '' is not a non-empty text"),
    ('{"use": null, "sets": {"a": {"x.y": 1}}}', "the parameter name 'x.y' is not"),
    ('{"use": null, "sets": {"a": {"m": 1}, "a": {"m": 2}}}', "the key 'a' is given two times"),
    ('{"use": null, "sets": {"a": {"m": 1, "m": 2}}}', "the key 'm' is given two times"),
    ('{"use": null, "sets": {"a": {"m": true}}}', "set 'a': m=True is a bool, give a finite"),
    ('{"use": null, "sets": {"a": {"m": "70"}}}', "set 'a': m='70' is a str, give a finite"),
    ('{"use": 3, "sets": {"a": {}}}', "use=3 is not a set; the sets are 'a'"),
    ('{"use": "a", "sets": {}}', "use='a' is not a set; there are no sets"),
    ("[" * 100_000, "it is not JSON: it is nested too deeply"),
])
def test_a_file_that_is_not_json_or_not_of_the_form_is_refused(tmp_path, text, words):
    path = craft_file(tmp_path, text)
    with pytest.raises(hs.InvalidDefinition, match=words) as caught:
        hs.load(path, params="a")
    assert caught.value.message.startswith(f"params file {tmp_path / 'small.params.json'}: ")
    with pytest.raises(hs.InvalidDefinition, match=words):
        hs.read_params(path)


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999", "1" + "0" * 400])
def test_a_value_that_is_not_finite_is_refused(tmp_path, number):
    path = craft_file(tmp_path, '{"use": "a", "sets": {"a": {"mass_kg": ' + number + "}}}")
    with pytest.raises(hs.InvalidDefinition,
                       match="set 'a': mass_kg=.* is not a finite number") as caught:
        hs.load(path)
    assert caught.value.message.startswith(f"params file {tmp_path / 'small.params.json'}: ")


def test_a_value_below_low_is_refused_from_a_set_and_from_a_mapping(tmp_path):
    path = craft_file(tmp_path, {"use": "a", "sets": {"a": {"mass_kg": 44.0}}})
    for params, source in ((None, f"the set 'a' of the params file {tmp_path / 'small.params.json'}"),
                           ({"mass_kg": 44.0}, "params= of hs.load")):
        with pytest.raises(hs.InvalidDefinition, match="is outside its range") as caught:
            hs.load(path, params=params)
        assert (f"value 44 from {source} is outside its range 45 to 75 (the craft file writes 55)"
                in caught.value.message)


def test_an_error_of_the_craft_file_with_values_from_outside_names_their_source(tmp_path):
    # Review of Task 6, M2: an error that craft(p) raises (not a range refusal) names the set.
    path = tmp_path / "small.py"
    path.write_text(CRAFT.replace('    twist_rad = math.radians(incidence_deg)\n',
                                  '    twist_rad = math.radians(incidence_deg)\n'
                                  '    assert mass_kg < 70.0, "too heavy for this wing"\n'))
    (tmp_path / f"small{SUFFIX}").write_text(json.dumps({"use": "heavy",
                                                         "sets": {"heavy": {"mass_kg": 72.0}}}))
    source = f"the set 'heavy' of the params file {tmp_path / 'small.params.json'}"
    with pytest.raises(hs.InvalidDefinition, match="too heavy for this wing") as caught:
        hs.load(path)
    assert f"(with the values of {source}): AssertionError" in caught.value.message
    assert caught.value.data["source"] == source
    with pytest.raises(hs.InvalidDefinition, match="too heavy") as caught:
        hs.load(path, params={"mass_kg": 72.0})
    assert "(with the values of params= of hs.load)" in caught.value.message
    path.write_text(CRAFT.replace('    twist_rad = math.radians(incidence_deg)\n',
                                  '    twist_rad = math.radians(incidence_deg)\n'
                                  '    assert mass_kg < 50.0, "too heavy for this wing"\n'))
    with pytest.raises(hs.InvalidDefinition, match="too heavy") as caught:
        hs.load(path, params={})                              # the written values: no source
    assert "with the values of" not in caught.value.message
    assert "source" not in caught.value.data


def test_a_value_from_outside_gives_the_ids_of_a_craft_file_that_writes_it(tmp_path):
    # The identity of a craft does not depend on where a value comes from.
    loaded = hs.load(craft_file(tmp_path), params={"mass_kg": 70})
    other = tmp_path / "other"
    other.mkdir()
    (other / "small.py").write_text(CRAFT.replace("55.0", "70.0"))
    assert hs.load(other / "small.py").craft.ids == loaded.craft.ids


@pytest.mark.parametrize("value", [math.nan, math.inf, True, "60"])
def test_a_mapping_with_a_value_that_is_not_a_finite_number_is_refused(tmp_path, value):
    path = craft_file(tmp_path)
    with pytest.raises(hs.InvalidDefinition, match=(
            rf"hs.load of the craft file {path}: params: mass_kg=.* (is not a finite number|"
            r"give a finite real number)")):
        hs.load(path, params={"mass_kg": value})


# The reader and the writer (stage 5: the studio writes this one file).


def test_write_then_read_gives_equal_sets_in_a_file_good_to_read(tmp_path):
    path = craft_file(tmp_path)
    sets = hs.ParamSets({"light": {"mass_kg": 50, "incidence_deg": 2.5}, "ballast": {"mass_kg": 70}},
                        use="ballast")
    assert hs.read_params(path) is None
    written = hs.write_params(path, sets)
    assert written == tmp_path / "small.params.json"
    assert hs.read_params(path) == sets
    assert written.read_text() == textwrap.dedent("""\
        {
          "use": "ballast",
          "sets": {
            "ballast": {
              "mass_kg": 70.0
            },
            "light": {
              "incidence_deg": 2.5,
              "mass_kg": 50.0
            }
          }
        }
        """)
    assert values(hs.load(path)) == {**WRITTEN, "mass_kg": 70.0}
    # Written again: the same bytes. No temporary file stays.
    before = written.read_bytes()
    hs.write_params(path, hs.read_params(path) or sets)
    assert written.read_bytes() == before and before.endswith(b"}\n")
    assert sorted(item.name for item in tmp_path.iterdir()) == ["small.params.json", "small.py"]
    # A float that is not exact in binary comes back with the same bits.
    exact = hs.ParamSets({"a": {"mass_kg": 55.54, "x": 0.1, "y": 1 / 3}})
    hs.write_params(path, exact)
    back = hs.read_params(path)
    assert back == exact and back is not None
    assert [v.hex() for v in back.sets["a"].values()] == [55.54.hex(), 0.1.hex(), (1 / 3).hex()]


def test_the_writer_keeps_the_mode_of_the_file(tmp_path):
    # Review of Task 6, M3: the temporary file must not give its mode 0o600 to the params file.
    path = craft_file(tmp_path)
    umask = os.umask(0o022)
    try:
        written = hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 60}}))
        assert written.stat().st_mode & 0o777 == 0o644          # a new file: 0o666 less the umask
        written.chmod(0o640)
        hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 61}}))
        assert written.stat().st_mode & 0o777 == 0o640          # the mode of before
    finally:
        os.umask(umask)


def test_a_params_file_belongs_to_a_craft_file_that_exists(tmp_path):
    # Review of Task 6, M5 and M6.
    path = craft_file(tmp_path)
    (tmp_path / "small.params.json").mkdir()                  # a folder with the name of the file
    with pytest.raises(hs.InvalidDefinition, match="it cannot be read: "):
        hs.read_params(path)
    (tmp_path / "small.params.json").rmdir()
    project = tmp_path / "project"
    project.mkdir()
    for wrong in (project, tmp_path / "small.txt"):
        with pytest.raises(hs.InvalidDefinition, match=r"is not a craft file \(.py\); a params "):
            hs.read_params(wrong)
        with pytest.raises(hs.InvalidDefinition, match=r"is not a craft file \(.py\)"):
            hs.write_params(wrong, hs.ParamSets({}))
    with pytest.raises(hs.InvalidDefinition, match="there is no craft file .*missing.py"):
        hs.write_params(tmp_path / "missing.py", hs.ParamSets({}))
    assert sorted(item.name for item in tmp_path.iterdir()) == ["project", "small.py"]


def test_the_writer_uses_a_temporary_file_and_a_rename(tmp_path, monkeypatch):
    path = craft_file(tmp_path)
    first = hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 60}}))
    before = first.read_bytes()
    renames: list[tuple[str, str]] = []

    def failed_rename(source: str, target: os.PathLike[str]) -> None:
        assert Path(source).parent == Path(target).parent == tmp_path.resolve()  # one folder
        renames.append((Path(source).name, Path(target).name))
        raise OSError("disk full")

    monkeypatch.setattr(params_module.os, "replace", failed_rename)
    with pytest.raises(OSError, match="disk full"):
        hs.write_params(path, hs.ParamSets({"b": {"mass_kg": 61}}, use="b"))
    (source, target), = renames
    assert source.startswith("small.params.json.") and source.endswith(".tmp")
    assert target == "small.params.json"
    assert first.read_bytes() == before  # the old file as it was
    assert sorted(item.name for item in tmp_path.iterdir()) == ["small.params.json", "small.py"]


def test_the_writer_replaces_the_target_of_a_link_and_keeps_the_link(tmp_path):
    path = craft_file(tmp_path)
    store = tmp_path / "store"
    store.mkdir()
    target = store / "kept.params.json"
    target.write_text(json.dumps({"use": None, "sets": {}}))
    link = tmp_path / "small.params.json"
    link.symlink_to(target)
    hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 60}}, use="a"))
    assert link.is_symlink() and link.resolve() == target.resolve()
    assert hs.read_params(path) == hs.ParamSets({"a": {"mass_kg": 60}}, use="a")
    assert sorted(item.name for item in store.iterdir()) == ["kept.params.json"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a read-only file")
def test_the_writer_refuses_a_read_only_file(tmp_path):
    path = craft_file(tmp_path)
    written = hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 60}}))
    before = written.read_bytes()
    written.chmod(0o444)
    with pytest.raises(PermissionError, match="the file is read-only; make it writable to "
                                              "change it"):
        hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 61}}))
    assert written.read_bytes() == before
    assert sorted(item.name for item in tmp_path.iterdir()) == ["small.params.json", "small.py"]


def test_the_writer_puts_the_text_on_the_disk_before_the_rename(tmp_path, monkeypatch):
    path = craft_file(tmp_path)
    steps: list[str] = []
    fsync, replace = params_module.os.fsync, params_module.os.replace

    def synced(handle: int) -> None:
        steps.append("fsync")
        fsync(handle)

    def renamed(source: str, target: str) -> None:
        steps.append("rename")
        replace(source, target)

    monkeypatch.setattr(params_module.os, "fsync", synced)
    monkeypatch.setattr(params_module.os, "replace", renamed)
    hs.write_params(path, hs.ParamSets({"a": {"mass_kg": 60}}))
    assert steps == ["fsync", "rename"]


def test_the_writer_refuses_a_use_that_is_not_a_set(tmp_path):
    path = craft_file(tmp_path)
    with pytest.raises(hs.InvalidDefinition, match=r"hs.ParamSets: use='heavy' is not a set; "
                                                    r"the sets are 'light'"):
        hs.write_params(path, hs.ParamSets({"light": {"mass_kg": 50}}, use="heavy"))
    with pytest.raises(hs.InvalidDefinition, match="sets is a dict, give an hs.ParamSets"):
        hs.write_params(path, {"use": None, "sets": {}})  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="is a params file; give the path of its craft"):
        hs.write_params(tmp_path / "small.params.json", hs.ParamSets({}))
    assert sorted(item.name for item in tmp_path.iterdir()) == ["small.py"]  # nothing written


def test_param_sets_are_frozen_checked_and_equal_by_value():
    one = hs.ParamSets({"b": {"y": 1, "x": 2.0}, "a": {}}, use="b")
    two = hs.ParamSets({"a": {}, "b": {"x": 2, "y": 1.0}}, "b")
    assert one == two and hash(one) == hash(two)
    assert list(one.sets) == ["a", "b"] and list(one.sets["b"]) == ["x", "y"]
    assert type(one.sets["b"]["y"]) is float
    assert one != hs.ParamSets(dict(one.sets))  # another use
    assert one.document() == {"use": "b", "sets": {"a": {}, "b": {"x": 2.0, "y": 1.0}}}
    with pytest.raises(AttributeError):
        one.use = "a"  # type: ignore[misc]
    with pytest.raises(TypeError):
        one.sets["c"] = {}  # type: ignore[index]
    with pytest.raises(TypeError):
        one.sets["b"]["x"] = 3.0  # type: ignore[index]
    given = {"a": {"m": 1.0}}
    made = hs.ParamSets(given)
    given["a"]["m"] = 2.0
    assert made.sets["a"]["m"] == 1.0  # a copy
    for sets, use, words in (({"a": {"m": True}}, None, "m=True is a bool"),
                             ({"a": {"m": math.nan}}, None, "is not a finite number"),
                             ({3: {}}, None, "the set name 3 is not a non-empty text"),
                             ({"a": {}}, "b", "use='b' is not a set; the sets are 'a'"),
                             ({"a": {}}, 1, "use=1 is not a set")):
        with pytest.raises(hs.InvalidDefinition, match=f"hs.ParamSets: .*{words}"):
            hs.ParamSets(sets, use)  # type: ignore[arg-type]


def test_a_parameter_records_the_written_value_beside_the_value():
    p = hs.Params({"mass_kg": 60}, source="a test")
    assert p.number("mass_kg", 55.54, low=45, high=75) == 60.0
    assert p.number("incidence_deg", 2, low=-5, high=5) == 2.0
    assert p.records == (hs.Parameter("mass_kg", 60.0, 45.0, 75.0, 55.54),
                         hs.Parameter("incidence_deg", 2.0, -5.0, 5.0, 2.0))
    assert p.records[0] != hs.Parameter("mass_kg", 60.0, 45.0, 75.0, 60.0)  # another written value
    assert p.unasked() == () and hs.Params({"x": 1}).unasked() == ("x",)
    with pytest.raises(hs.InvalidDefinition, match=r"value 80 from a test is outside its range"):
        hs.Params({"mass_kg": 80}, source="a test").number("mass_kg", 55, low=45, high=75)


# The MiniPOC craft file: each parameter moves its own layer id and the whole id only
# (inventory B.1).


def _moved(one: hs.Craft, two: hs.Craft) -> set[str]:
    return {name for name in hs.CraftIds._fields
            if getattr(one.ids, name) != getattr(two.ids, name)}


@pytest.fixture(scope="module")
def minipoc_written() -> hs.Loaded:
    return hs.load(MINIPOC, params={})


def test_the_mass_of_the_minipoc_moves_the_mass_id_and_the_whole_id_only(minipoc_written):
    moved = hs.load(MINIPOC, params={"mass_kg": 56.54})
    assert moved.craft.body.mass_kg == 56.54
    assert _moved(minipoc_written.craft, moved.craft) == {"mass", "whole"}


def test_the_incidence_of_the_minipoc_moves_the_shape_id_and_the_whole_id_only(minipoc_written):
    moved = hs.load(MINIPOC, params={"incidence_deg": 2.5})
    assert _moved(minipoc_written.craft, moved.craft) == {"shape", "whole"}


def test_the_loader_of_the_baseline_reads_no_params_file(tmp_path, minipoc_written):
    # A params file beside a copy of the MiniPOC craft file (stage 5 writes one beside
    # vessels/minipoc/minipoc.py): hs.load reads it by default, the loader of the baseline not.
    copy = tmp_path / "minipoc.py"
    shutil.copy(MINIPOC, copy)
    (tmp_path / "assets").symlink_to(MINIPOC.parent / "assets")
    (tmp_path / "hull.glb").symlink_to(MINIPOC.parent / "hull.glb")
    hs.write_params(copy, hs.ParamSets({"heavy": {"mass_kg": 60.0}}, use="heavy"))
    assert hs.load(copy).craft.body.mass_kg == 60.0
    craft, _ = crafts._loaded(str(copy))  # pyright: ignore[reportPrivateUsage]
    assert craft.body.mass_kg == 55.54
    assert craft.ids == hs.load(copy, params={}).craft.ids
    assert craft.ids.mass == minipoc_written.craft.ids.mass
