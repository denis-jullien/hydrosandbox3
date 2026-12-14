"""`hs.sensitivity`: the derivatives of the outputs of a trim to the parameters of a craft file by
central differences, with two step sizes (design 7.4; stage 4 of the craft in Python, Task 9).

The craft file of these tests is the craft S of `tests/k0.py` (the reference boat with the drag
tables of `tests/data/tables/boat` in the setting "tripped") on Warp, with three parameters:
`mass_kg` on the body mass, `twist_deg` on the middle section of the front foil and `lag_s` on
the time constant of the actuator `rake` (no trim reads it). Its trim is
that of `k0.boat_trim` at 8 m/s (the speed and three commands pinned; the pitch and `rake_cmd`
solved): at 8 m/s a trim of S settles in 251 steps (1.1 s), at 6 m/s in 324 (1.4 s).

The test time is a rule of the owner (the whole file below 30 s, no test above 10 s). So one
module fixture makes the real sensitivity one time, with one parameter (`mass_kg`: 5 trims), on a
counting store. The hand computation and the second call use that store (they read the kept
trims: no march). A real run with `twist_deg` (4 more trims and meshes) is not in this file; the
path of two parameters is tested with no GPU (the count and the one store of a call), and the
MiniPOC measure of the task has two parameters. The refusals of the arguments, the parameters
and the steps run no mesh and no build; a refusal of an output makes one build and reads the
kept base trim (no march).
"""

import dataclasses
import gc
import json
from collections import Counter
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from k0 import CountingStore, boat_trim

import hydrosandbox as hs
from hydrosandbox.health import HealthLine, Kind, grouped
from hydrosandbox.project import sensitivity as sensitivity_module
from hydrosandbox.sim.simulator import VISCOUS_SETTING_KIND
from hydrosandbox.sim.trim import TrimProblem, context_of
from hydrosandbox.sim.validity import SECTION_STALL_KIND
from hydrosandbox.solver.drag_tables import (
    DRAG_TABLE_LOW_CONFIDENCE_KIND,
    DRAG_TABLE_OPEN_SWEEP_KIND,
)
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "tests" / "data" / "tables" / "boat"

HEAD = """\
import math

import hydrosandbox as hs

TABLES = {tables!r}


def craft(p):
    mass_kg = p.number("mass_kg", 70.0, low=60.0, high=80.0)
    twist_deg = p.number("twist_deg", 0.0, low=-2.0, high=2.0)
    lag_s = p.number("lag_s", 0.05, low=0.02, high=0.1)
    naca4412 = hs.Airfoil.naca4("4412")
    naca0012 = hs.Airfoil.naca4("0012")
    body = hs.Body(mass_kg, (0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    flap_port = hs.Flap("flap_port", 0.75, limits_rad=(-0.35, 0.35), eta=(0.0, 0.5))
    flap_stbd = hs.Flap("flap_stbd", 0.75, limits_rad=(-0.35, 0.35), eta=(0.5, 1.0))
    rake = hs.Joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.26, 0.26))
    yaw = hs.Joint("yaw", (-0.83, 0.0, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.35, 0.35),
                   parent=rake)
    front_foil = hs.Foil("front_foil", sections=(
        hs.Section((-0.05, -0.40, 0.45), 0.10, naca4412),
        hs.Section((0.0, 0.0, 0.45), 0.14, naca4412, twist_rad=math.radians(twist_deg)),
        hs.Section((-0.05, 0.40, 0.45), 0.10, naca4412)), flaps=(flap_port, flap_stbd))
    front_strut = hs.Strut("front_strut", sections=(
        hs.Section((-0.01, 0.0, 0.0), 0.10, naca0012),
        hs.Section((-0.01, 0.0, 0.444), 0.10, naca0012)), ends_on={{"last": front_foil}})
    elevator = hs.Foil("elevator", sections=(
        hs.Section((-0.85, -0.22, 0.45), 0.08, naca0012),
        hs.Section((-0.85, 0.0, 0.45), 0.08, naca0012),
        hs.Section((-0.85, 0.22, 0.45), 0.08, naca0012)), on=yaw)
    rudder = hs.Strut("rudder", sections=(
        hs.Section((-0.85, 0.0, 0.0), 0.08, naca0012),
        hs.Section((-0.85, 0.0, 0.45), 0.08, naca0012)), on=yaw, ends_on={{"last": elevator}})
    prop = hs.Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 100.0))
    actuators = [hs.FirstOrder("flap_port", flap_port, 0.05),
                 hs.FirstOrder("flap_stbd", flap_stbd, 0.05),
                 hs.FirstOrder("rake", rake, lag_s), hs.FirstOrder("yaw", yaw, 0.05),
                 hs.FirstOrder("prop", prop, 0.1)]
    return hs.Craft("small", [front_foil, front_strut, elevator, rudder, prop], body=body,
                    actuators=actuators, axes=hs.Axes.BODY)
"""

SOLVE = """

def solve(p):
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    tables=hs.read_section_tables(TABLES), transition="tripped", engine="warp",
                    free_surface="none")
"""

OUTPUTS = ("pitch", "rake_cmd", "heave", "force_x", "force_y", "moment_x", "moment_z")
"""Two solved values, a derived value and the four rows that the trim does not solve."""

UNITS = ("rad", "rad", "m/s", "N", "N", "N m", "N m")
"""The unit of each output of `OUTPUTS`."""

MASS_RANGE_KG = (60.0, 80.0)

NAMES = ("the outputs of this trim are the values pitch, rake_cmd, surge, heave and the rows "
         "force_x, force_y, moment_x, moment_z")
"""The text of the outputs of the trim of S in a refusal of `of`."""

SPEED_MS = 8.0


def write(folder: Path, *, solve: bool = True) -> Path:
    """The craft file of S with its two parameters in `folder` (with `solve(p)` or not)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "small.py"
    path.write_text(HEAD.format(tables=str(TABLES)) + (SOLVE if solve else ""))
    return path


def case_of(craft: hs.Craft) -> hs.TrimCase:
    """The trim case of `k0.boat_trim` at `SPEED_MS`, with the handles of `craft`."""
    pins, ties = boat_trim(craft)
    return hs.TrimCase({**pins, hs.flight.speed: SPEED_MS}, ties=ties)


class Made(NamedTuple):
    path: Path
    store: CountingStore
    case: hs.TrimCase
    result: hs.Sensitivity
    counts: dict[str, int]


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Made:
    """The sensitivity of the outputs to `mass_kg`, made one time on a counting store, and
    the counts of the store after the call."""
    folder = tmp_path_factory.mktemp("sensitivity")
    path = write(folder)
    store = CountingStore(folder / "kept")
    case = case_of(hs.load(path).craft)
    result = hs.sensitivity(path, OUTPUTS, ("mass_kg",), trim=case, store=store)
    return Made(path, store, case, result, dict(store.counts))


@pytest.fixture
def no_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mesh or a build in `hs.sensitivity` fails the test."""
    def fail(*args: object, **kwargs: object) -> Any:
        raise AssertionError("hs.sensitivity made a mesh or a build")
    monkeypatch.setattr(sensitivity_module, "mesh", fail)
    monkeypatch.setattr(sensitivity_module, "build", fail)


def outputs_by_hand(path: Path, params: dict[str, float], store: Store) -> dict[str, float]:
    """The outputs of the trim of the craft file at `params`, with the public calls and
    the handles of the craft of this load."""
    loaded = hs.load(path, params=params)
    craft, solve = loaded.craft, loaded.solve
    assert solve is not None
    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    case = case_of(craft)
    trim = sim.trim_problem(motion=case.motion, ties=case.ties).solve(case.pins)
    # The names that hs.sensitivity accepts before a build hold each name of a real trim
    # (review of Task 12, m2): its values and the rows.
    known = set(sensitivity_module._known_outputs(craft, case))  # pyright: ignore[reportPrivateUsage]
    rows = set(sensitivity_module._ROWS)  # pyright: ignore[reportPrivateUsage]
    assert {handle.name for handle in trim.values} | rows <= known
    out = {"pitch": trim[hs.flight.pitch], "rake_cmd": trim[craft.thing("rake", hs.Joint).command],
           "heave": trim[hs.flight.heave], "force_x": trim.row_left(hs.rows.force_x),
           "force_y": trim.row_left(hs.rows.force_y), "moment_x": trim.row_left(hs.rows.moment_x),
           "moment_z": trim.row_left(hs.rows.moment_z)}
    del trim, sim
    gc.collect()
    return out


# The real derivatives (one module fixture, on the GPU)


@pytest.mark.gpu
def test_the_first_call_makes_one_trim_for_the_base_and_four_for_a_parameter(made):
    # 1 + 4 * len(to) trims; mass_kg moves no shape: the one store of the call keeps one mesh.
    assert made.counts == {"trim": 5, "mesh": 1}
    assert made.result.outputs == OUTPUTS and made.result.parameters == ("mass_kg",)
    assert made.result.fractions == (0.01, 0.02)
    low, high = MASS_RANGE_KG
    assert made.result.steps == {"mass_kg": (0.01 * (high - low), 0.02 * (high - low))}
    assert made.result.units == dict(zip(OUTPUTS, UNITS, strict=True))
    assert made.result.values == {"mass_kg": 70.0}
    # The health lines of each trim, by label. Each trim of S has the 7 lines of its section
    # tables (the setting, a low confidence, the open sweeps), and no other line.
    health = made.result.health
    assert list(health) == ["base", "mass_kg +0.01", "mass_kg -0.01", "mass_kg +0.02",
                            "mass_kg -0.02"]
    base = made.result.health_lines["base"]
    assert len(health["base"]) == 7 and Counter(line.kind for line in base) == {
        VISCOUS_SETTING_KIND: 1, DRAG_TABLE_LOW_CONFIDENCE_KIND: 1, DRAG_TABLE_OPEN_SWEEP_KIND: 5}
    assert all(line.origin == "build" for line in base)
    assert all(lines == health["base"] for lines in health.values())


@pytest.mark.gpu
def test_the_derivatives_are_the_central_differences_of_trims_made_by_hand(made):
    store = made.store
    before = dict(store.counts)
    base = hs.load(made.path)
    values = {each.name: each.value for each in base.params}
    assert values == {"mass_kg": 70.0, "twist_deg": 0.0, "lag_s": 0.05}
    assert dict(made.result.base) == outputs_by_hand(made.path, values, store)
    low, high = MASS_RANGE_KG
    for index, fraction in enumerate((0.01, 0.02)):
        step = fraction * (high - low)
        plus = outputs_by_hand(made.path, {**values, "mass_kg": 70.0 + step}, store)
        minus = outputs_by_hand(made.path, {**values, "mass_kg": 70.0 - step}, store)
        for name in OUTPUTS:
            # Equal by bits.
            assert made.result.derivative(name, "mass_kg")[index] == (
                (plus[name] - minus[name]) / (2.0 * step)), (name, fraction)
    # The hand computation made its own cases with the handles of each craft and read the
    # trims of the call: one key for the crafts of each load, and the same crafts.
    assert store.counts == before
    assert made.result.derivative("pitch", "mass_kg")[0] != 0.0


@pytest.mark.gpu
def test_a_second_call_with_the_same_store_makes_no_trim_and_no_mesh(made):
    before = dict(made.store.counts)
    again = hs.sensitivity(made.path, OUTPUTS, ("mass_kg",), trim=made.case, store=made.store)
    assert made.store.counts == before
    assert again == made.result


@pytest.mark.gpu
def test_a_pinned_value_and_a_solved_row_are_refused(made):
    before = dict(made.store.counts)
    for name, text in (("speed", "'speed', which the trim case pins"),
                       ("flap_stbd_cmd", "'flap_stbd_cmd', which the trim case pins"),
                       ("force_z", "the row 'force_z', which the trim solves"),
                       ("moment_y", "the row 'moment_y', which the trim solves")):
        with pytest.raises(hs.InvalidDefinition, match="derivative is 0 by definition") as error:
            hs.sensitivity(made.path, ("pitch", name), ("mass_kg",), trim=made.case,
                           store=made.store)
        assert text in error.value.message
        assert NAMES in error.value.message
    # A name that the craft knows (it passes the check before the build: a flight quantity)
    # but that this trim does not give: refused after the base trim (review of Task 12, I-1).
    # `rake.angle` is not such a name: a trim holds no signal, so the check before the build
    # refuses it and names the command `rake_cmd`.
    with pytest.raises(hs.UnknownKeys, match="'roll_rate', which is not an output of the trim"
                       ) as unknown:
        hs.sensitivity(made.path, ("pitch", "roll_rate"), ("mass_kg",), trim=made.case,
                       store=made.store)
    assert NAMES in unknown.value.message
    assert made.store.counts == before  # the base trim was read back: no trim


@pytest.mark.gpu
def test_the_difference_the_table_and_the_document(made):
    result = made.result
    for name in OUTPUTS:
        small, large = result.derivative(name, "mass_kg")
        assert result.difference(name, "mass_kg") == small - large
    lines = result.table().splitlines()
    assert lines[0] == ("derivatives of the trim by central differences, steps 0.01 and 0.02 of "
                        "the range of each parameter")
    assert lines[1] == "  mass_kg = 70 kg: steps 0.2 and 0.4 kg"
    assert lines[2].split() == ["output", "parameter", "base", "d", "(step", "0.01)", "d",
                                "(step", "0.02)", "difference", "difference", "/", "d", "unit"]
    rows = lines[3:3 + len(OUTPUTS)]  # one row for each output and parameter
    for line, name, unit in zip(rows, OUTPUTS, UNITS, strict=True):
        small, large = result.derivative(name, "mass_kg")
        assert line.split()[:2] == [name, "mass_kg"] and line.endswith(f"{unit}/kg"), line
        # The difference relative to the derivative with the small step.
        ratio = "-" if small == 0.0 else f"{(small - large) / small:.2g}"
        assert f"  {ratio}  " in line, line
    # Then the health lines of the base trim; no side trim has another line.
    assert lines[3 + len(OUTPUTS):] == ["health lines of the base trim:",
                                        *(f"  {line}" for line in result.health["base"])]
    document = result.document()
    assert json.loads(json.dumps(document, allow_nan=False)) == document
    assert document["derivatives"]["pitch"]["mass_kg"] == list(result.derivative("pitch",
                                                                                   "mass_kg"))
    assert document["base"] == dict(result.base) and document["steps"] == {"mass_kg": [0.2, 0.4]}
    assert document["values"] == {"mass_kg": 70.0}
    assert document["health"] == {label: list(lines) for label, lines in result.health.items()}
    assert document["health_lines"] == {
        label: [group.document() for group in grouped(lines)]
        for label, lines in result.health_lines.items()}
    # The call: the craft file as given, the trim case and the set of the base values (no
    # params file: None).
    assert document["path"] == str(made.path) and result.path == str(made.path)
    assert document["trim"] == made.case.document() and result.trim == made.case
    assert document["set"] is None
    with pytest.raises(hs.UnknownKeys, match="did you mean 'mass_kg'"):
        result.derivative("pitch", "mass")


@pytest.mark.gpu
def test_a_health_line_of_a_side_trim_shows_in_health_table_and_document(made, monkeypatch):
    # One side trim gets a line that the base trim does not have: the solve of the trim problem
    # adds it to the trim of the plus side of the fraction 0.01 (mass 70.2 kg). The trims are
    # read from the store of the fixture (no march).
    solve = TrimProblem.solve
    heavy = 70.0 + 0.01 * (MASS_RANGE_KG[1] - MASS_RANGE_KG[0])

    test_line = Kind("a_test_line").line("a line of the test")

    def with_line(self, pins, guess=None):
        trim = solve(self, pins, guess)
        if context_of(self).craft.body.mass_kg == heavy:
            return dataclasses.replace(trim, health_lines=(*trim.health_lines, test_line))
        return trim

    monkeypatch.setattr(TrimProblem, "solve", with_line)
    before = dict(made.store.counts)
    result = hs.sensitivity(made.path, OUTPUTS, ("mass_kg",), trim=made.case, store=made.store)
    assert made.store.counts == before
    assert result.derivatives == made.result.derivatives
    assert sorted(result.health["mass_kg +0.01"]) == sorted(
        (*made.result.health["base"], "a line of the test"))
    assert [line for line in result.health_lines["mass_kg +0.01"]
            if line.kind == test_line.kind] == [test_line]
    assert all(lines == result.health["base"] for label, lines in result.health.items()
               if label != "mass_kg +0.01")
    assert result.table().splitlines()[-3:] == [
        "health lines of the side trims that differ from those of the base trim:",
        "  mass_kg +0.01 (mass_kg=70.2):", "    a line of the test"]
    assert "a line of the test" in result.document()["health"]["mass_kg +0.01"]


# With no GPU


def test_a_trim_case_of_one_load_is_equal_for_the_craft_of_another_load(tmp_path):
    path = write(tmp_path)
    light = hs.load(path, params={"mass_kg": 61.0, "twist_deg": 1.0}).craft
    heavy = hs.load(path, params={"mass_kg": 79.0}).craft
    assert light.ids.mass != heavy.ids.mass and light.ids.shape != heavy.ids.shape
    assert case_of(light) == case_of(heavy)
    assert case_of(light).document() == case_of(heavy).document()


def test_with_no_store_one_store_in_memory_serves_the_whole_call(tmp_path, monkeypatch):
    # Two parameters: 1 + 4 * 2 simulators, one store in memory for all, each side a whole
    # mapping (the base values and the one moved value).
    path = write(tmp_path)
    calls: list[tuple[Store, dict[str, float]]] = []

    def outputs(side, names, case, store, device, site, *, check):
        loaded, _ = side
        values = {each.name: each.value for each in loaded.params}
        calls.append((store, values))
        return {name: values["mass_kg"] + 10.0 * values["twist_deg"] for name in names}, {}, ()

    monkeypatch.setattr(sensitivity_module, "_outputs", outputs)
    result = hs.sensitivity(path, ("pitch",), ("mass_kg", "twist_deg"), trim=case_of(
        hs.load(path).craft), params={"mass_kg": 65.0})
    assert len(calls) == 1 + 4 * 2
    mass, twist = (0.01 * 20.0, 0.02 * 20.0), (0.01 * 4.0, 0.02 * 4.0)
    stores = {id(store) for store, _ in calls}
    assert len(stores) == 1 and calls[0][0].folder is None
    assert [values for _, values in calls] == [
        {"mass_kg": 65.0, "twist_deg": 0.0, "lag_s": 0.05},
        {"mass_kg": 65.0 + mass[0], "twist_deg": 0.0, "lag_s": 0.05},
        {"mass_kg": 65.0 - mass[0], "twist_deg": 0.0, "lag_s": 0.05},
        {"mass_kg": 65.0 + mass[1], "twist_deg": 0.0, "lag_s": 0.05},
        {"mass_kg": 65.0 - mass[1], "twist_deg": 0.0, "lag_s": 0.05},
        {"mass_kg": 65.0, "twist_deg": 0.0 + twist[0], "lag_s": 0.05},
        {"mass_kg": 65.0, "twist_deg": 0.0 - twist[0], "lag_s": 0.05},
        {"mass_kg": 65.0, "twist_deg": 0.0 + twist[1], "lag_s": 0.05},
        {"mass_kg": 65.0, "twist_deg": 0.0 - twist[1], "lag_s": 0.05}]
    assert result.steps == {"mass_kg": mass, "twist_deg": twist}
    assert result.base == {"pitch": 65.0}
    assert len(result.table().splitlines()) == 1 + 2 + 1 + 1 * 2  # one row by output, parameter
    step = twist[0]
    assert result.derivative("pitch", "twist_deg")[0] == (
        (65.0 + 10.0 * (0.0 + step)) - (65.0 + 10.0 * (0.0 - step))) / (2.0 * step)


@pytest.mark.parametrize("params", [None, "heavy"])
def test_the_base_is_the_set_in_use_or_the_set_named_of_the_params_file(tmp_path, monkeypatch,
                                                                         params):
    path = write(tmp_path)
    hs.write_params(path, hs.ParamSets({"heavy": {"mass_kg": 75.0}},
                                       use="heavy" if params is None else None))
    calls: list[dict[str, float]] = []

    def outputs(side, names, case, store, device, site, *, check):
        loaded, _ = side
        calls.append({each.name: each.value for each in loaded.params})
        return {name: 0.0 for name in names}, {}, ()

    monkeypatch.setattr(sensitivity_module, "_outputs", outputs)
    result = hs.sensitivity(path, ("pitch",), ("mass_kg",), trim=case_of(hs.load(path).craft),
                            params=params)
    assert result.values == {"mass_kg": 75.0}
    # A derivative of 0: a dash in the column of the relative difference (the stand-in gives
    # no unit for the output).
    assert result.table().splitlines()[-1].split()[-2:] == ["-", "1/kg"]
    step = (0.01 * 20.0, 0.02 * 20.0)
    assert calls == [{"mass_kg": 75.0, "twist_deg": 0.0, "lag_s": 0.05},
                     {"mass_kg": 75.0 + step[0], "twist_deg": 0.0, "lag_s": 0.05},
                     {"mass_kg": 75.0 - step[0], "twist_deg": 0.0, "lag_s": 0.05},
                     {"mass_kg": 75.0 + step[1], "twist_deg": 0.0, "lag_s": 0.05},
                     {"mass_kg": 75.0 - step[1], "twist_deg": 0.0, "lag_s": 0.05}]


@pytest.mark.parametrize(("change", "error", "texts"), [
    ({"fractions": (1e-12, 2e-12)}, hs.InvalidDefinition,
     (("the step 2e-11 of the parameter 'mass_kg' (fraction 1e-12 of its range 60 to 80) "
       "moves no id that a trim reads"), "below the 9th significant digit of the value",
      "give a larger fraction")),
    ({"to": ("lag_s",)}, hs.InvalidDefinition,
     (("the parameter 'lag_s' moves nothing that a trim reads: at the two ends of its range "
       "(0.02 and 0.1) the layer ids"), "are those of the base value",
      "it moves the actuation id only", "its derivative is 0 for each output",
      "remove it from `to`")),
    ({"fractions": (0.4, 0.6)}, hs.InvalidDefinition,
     ("the step 12 of the parameter 'mass_kg'", "goes outside the range", "82.0 is above 80")),
    ({"to": ("twist_deg",), "params": {"twist_deg": -1.5}, "fractions": (0.1, 0.2)},
     hs.InvalidDefinition, ("the step 0.8 of the parameter 'twist_deg'", "is below -2")),
    ({"to": ("mass",)}, hs.UnknownKeys,
     ("'mass' (did you mean 'mass_kg'?)", "its parameters are 'mass_kg', 'twist_deg', 'lag_s'")),
    ({"of": "pitch"}, hs.InvalidDefinition, ("of='pitch' is a str",)),
    ({"of": ("pitch", "pich")}, hs.UnknownKeys,
     ("of names 'pich' (did you mean 'pitch'?), which no trim of the craft 'small' gives",
      "force_x, force_y, force_z, moment_x, moment_y, moment_z")),
    ({"of": ("pitch", "rake.angle")}, hs.UnknownKeys,
     (("of names 'rake.angle' (did you mean 'rake_cmd'?), which no trim of the craft 'small' "
       "gives"), "the angle of a joint or a flap and the speed of a propeller are their commands")),
    ({"of": ("pitch", "prop.speed")}, hs.UnknownKeys,
     ("of names 'prop.speed' (did you mean 'prop_cmd'?)",)),
    ({"of": ("angle",)}, hs.UnknownKeys,
     ("of names 'angle'", "which no trim of the craft 'small' gives")),
    ({"to": ()}, hs.InvalidDefinition, ("to is empty",)),
    ({"of": ("pitch", "pitch")}, hs.InvalidDefinition, ("of gives 'pitch' two times",)),
    ({"trim": {}}, hs.InvalidDefinition, ("trim is dict, give TrimCase",)),
    ({"store": "kept"}, hs.InvalidDefinition, ("store is str, give Store",)),
    ({"fractions": (0.02, 0.01)}, hs.InvalidDefinition, ("the small fraction of the range first",)),
    ({"fractions": (0.01,)}, hs.InvalidDefinition, ("give two numbers",)),
])
def test_refusals_come_before_any_mesh_or_build(tmp_path, no_build, change, error, texts):
    path = write(tmp_path)
    given: dict[str, Any] = {"of": ("pitch",), "to": ("mass_kg",),
                             "trim": case_of(hs.load(path).craft), **change}
    with pytest.raises(error) as raised:
        hs.sensitivity(path, given.pop("of"), given.pop("to"), **given)
    for text in texts:
        assert text in raised.value.message, raised.value.message


def test_a_craft_file_with_no_solve_is_refused_before_any_build(tmp_path, no_build):
    path = write(tmp_path, solve=False)
    with pytest.raises(hs.InvalidDefinition, match=r"has no solve\(p\); a trim needs the solve"):
        hs.sensitivity(path, ("pitch",), ("mass_kg",), trim=case_of(hs.load(path).craft))


def test_a_command_tied_to_a_pinned_command_is_pinned_and_one_tied_to_a_solved_is_not():
    # Review of Task 9, M2: the rule of the pinned outputs, with no trim.
    from hydrosandbox.sim.trim import ROLE_DERIVED, ROLE_NO_EFFECT, ROLE_PINNED, ROLE_SOLVED, Role

    boat = hs.reference_boat()
    command = {name: boat.thing(name, kind).command for name, kind in (
        ("flap_port", hs.Flap), ("flap_stbd", hs.Flap), ("rake", hs.Joint), ("yaw", hs.Joint),
        ("prop", hs.Propeller))}
    roles: dict[Any, Role] = {
        hs.flight.speed: ROLE_PINNED, command["flap_port"]: ROLE_PINNED,
        command["prop"]: ROLE_NO_EFFECT, command["rake"]: ROLE_SOLVED,
        command["flap_stbd"]: ROLE_DERIVED, command["yaw"]: ROLE_DERIVED}
    ties = {command["flap_stbd"]: command["flap_port"], command["yaw"]: command["rake"]}
    pinned = sensitivity_module._pinned(roles, ties)  # pyright: ignore[reportPrivateUsage]
    assert pinned == {"speed": "pins", "flap_port_cmd": "pins", "prop_cmd": "pins",
                      "flap_stbd_cmd": "ties to the pinned command 'flap_port_cmd'"}
    by_name = {handle.name: handle for handle in roles}
    case = hs.TrimCase({hs.flight.speed: 6.0}, ties=ties)
    check = sensitivity_module._check_outputs  # pyright: ignore[reportPrivateUsage]
    check(("yaw_cmd", "rake_cmd", "force_x"), by_name, pinned, {"force_z"}, case, "here")
    with pytest.raises(hs.InvalidDefinition, match=(
            r"of names 'flap_stbd_cmd', which the trim case ties to the pinned command "
            r"'flap_port_cmd' \(")):
        check(("flap_stbd_cmd",), by_name, pinned, {"force_z"}, case, "here")


def test_an_error_of_a_mesh_or_a_build_names_the_values_of_the_load(tmp_path, monkeypatch):
    # Review of Task 9, M7: the note that names the load is on an error of the mesh and of the
    # build too, not only on an error of the trim.
    path = write(tmp_path)

    def bad_mesh(*args: object, **kwargs: object) -> Any:
        raise hs.InvalidDefinition("a mesh that the test refuses")

    monkeypatch.setattr(sensitivity_module, "mesh", bad_mesh)
    with pytest.raises(hs.InvalidDefinition, match="a mesh that the test refuses") as raised:
        hs.sensitivity(path, ("pitch",), ("mass_kg",), trim=case_of(hs.load(path).craft))
    note = (f"hs.sensitivity: the mesh, the build or the trim of the craft file {path} at the "
            "base values")
    assert raised.value.__notes__ == [note]


def test_a_missing_wave_table_names_the_values_of_the_load(tmp_path):
    # Final fix wave, item 1: `MissingWaveTable` is an `HsError`, so the note that names the load
    # is on it too. A real missing table on the reference engine (no GPU).
    missing = tmp_path / "no_such_table.npz"
    folder = tmp_path / "boat"
    path = write(folder, solve=False)
    path.write_text(path.read_text() + SOLVE.replace(
        'engine="warp",\n                    free_surface="none")',
        f'engine="reference",\n                    free_surface="wave", wave_table={str(missing)!r})'))
    with pytest.raises(hs.MissingWaveTable, match="make_wave_table.py") as raised:
        hs.sensitivity(path, ("pitch",), ("mass_kg",), trim=case_of(hs.load(path).craft))
    assert raised.value.data["path"] == str(missing)
    note = (f"hs.sensitivity: the mesh, the build or the trim of the craft file {path} at the "
            "base values")
    assert raised.value.__notes__ == [note]


def _record(health: dict[str, tuple[HealthLine, ...]]) -> hs.Sensitivity:
    """A made sensitivity of one output and one parameter with the health lines `health`."""
    return hs.Sensitivity(("pitch",), ("mass_kg",), (0.01, 0.02), {"mass_kg": (0.2, 0.4)},
                          {"pitch": 0.01}, {"pitch": {"mass_kg": (1e-3, 1e-3)}},
                          {"pitch": "rad"}, {"mass_kg": 70.0}, health)


def test_the_document_holds_the_craft_file_the_trim_case_and_the_set(tmp_path):
    case = case_of(hs.load(write(tmp_path)).craft)
    made = dataclasses.replace(_record({"base": ()}), path="boats/boat.py", trim=case,
                               set_name="light")
    document = made.document()
    assert json.loads(json.dumps(document, allow_nan=False)) == document
    assert (document["path"], document["trim"], document["set"]) == (
        "boats/boat.py", case.document(), "light")
    empty = _record({"base": ()}).document()  # made by hand with no call: not known
    assert (empty["path"], empty["trim"], empty["set"]) == (None, None, None)


def _health_block(result: hs.Sensitivity) -> list[str]:
    lines = result.table().splitlines()
    return lines[lines.index("health lines of the base trim:"):]


VISCOUS = Kind("a_test_viscous")
COMMAND = Kind("a_test_command")


def test_a_side_line_that_differs_from_a_base_line_only_by_its_numbers_is_not_shown_again():
    # Re-review of Task 9; change 13 of design 19.46: the lines are compared by their condition
    # (the kind, the subject, the origin), so a side line of a condition of the base with other
    # numbers is not shown again.
    base = (VISCOUS.line("viscous: Re 1.2e+06 at strip 3", subject=("3",)),
            COMMAND.line("rake_cmd is 0.25 rad, near its travel 0.26 rad", subject=("rake_cmd",)))
    side = (VISCOUS.line("viscous: Re 1.21e+06 at strip 3", subject=("3",)),
            COMMAND.line("rake_cmd is 0.2501 rad, near its travel 0.26 rad",
                         subject=("rake_cmd",)),
            Kind("a_test_new").line("a new line 7"))
    result = _record({"base": base, "mass_kg +0.01": side, "mass_kg -0.01": base,
                      "mass_kg +0.02": base, "mass_kg -0.02": base})
    assert _health_block(result) == [
        "health lines of the base trim:", *(f"  {line.text}" for line in base),
        "health lines of the side trims that differ from those of the base trim:",
        "  mass_kg +0.01 (mass_kg=70.2):", "    a new line 7"]
    texts = [line.text for line in side]
    assert result.health["mass_kg +0.01"] == tuple(texts)           # each line as it is
    assert result.document()["health"]["mass_kg +0.01"] == texts
    assert result.health_lines["mass_kg +0.01"] == side


def test_a_base_line_that_a_side_trim_lost_is_shown_as_without():
    base = (COMMAND.line("rake_cmd is 0.25 rad, near its travel 0.26 rad", subject=("rake_cmd",)),
            VISCOUS.line("viscous: Re 1.2e+06"))
    result = _record({"base": base, "mass_kg +0.01": base, "mass_kg -0.01": base,
                      "mass_kg +0.02": base,
                      "mass_kg -0.02": (VISCOUS.line("viscous: Re 1.3e+06"),)})
    assert _health_block(result)[-2:] == [
        "  mass_kg -0.02 (mass_kg=69.6):",
        "    without: rake_cmd is 0.25 rad, near its travel 0.26 rad"]
    # With no line on any trim there is no block.
    assert "health" not in _record({"base": ()}).table()


def test_two_things_are_two_conditions_and_another_value_is_one_condition():
    # Review of Task 12, m1 (change 13 of design 19.46: the condition in place of the shape):
    # flap_1 and flap_2 are two subjects, so two conditions; a line that differs from a base line
    # only by its value is one condition.
    def line(command: str, value: float) -> HealthLine:
        return COMMAND.line(f"the command {command} is {value:g} rad, outside its travel",
                            subject=(command,))

    base, other, value = (line("flap_1_cmd", 0.3),), (line("flap_2_cmd", 0.3),), \
        (line("flap_1_cmd", 0.31),)
    result = _record({"base": base, "mass_kg +0.01": other, "mass_kg -0.01": value,
                      "mass_kg +0.02": base, "mass_kg -0.02": base})
    assert _health_block(result)[-4:] == [
        "health lines of the side trims that differ from those of the base trim:",
        "  mass_kg +0.01 (mass_kg=70.2):", f"    {other[0].text}", f"    without: {base[0].text}"]


def test_two_names_that_differ_only_after_their_first_digit_are_two_conditions():
    # Review of Task 13, m1: flap_12 and flap_13 are two subjects, so two conditions.
    base = (COMMAND.line("the command flap_12_cmd is 0.3 rad, outside its travel",
                         subject=("flap_12_cmd",)),)
    other = (COMMAND.line("the command flap_13_cmd is 0.3 rad, outside its travel",
                          subject=("flap_13_cmd",)),)
    result = _record({"base": base, "mass_kg +0.01": other, "mass_kg -0.01": base,
                      "mass_kg +0.02": base, "mass_kg -0.02": base})
    assert _health_block(result)[-4:] == [
        "health lines of the side trims that differ from those of the base trim:",
        "  mass_kg +0.01 (mass_kg=70.2):", f"    {other[0].text}", f"    without: {base[0].text}"]


def test_the_sensitivity_table_compares_conditions():
    # Change 13 of design 19.46: a line of a side trim is new when no line of the base trim has
    # its condition (the kind, the subject, the origin, the start-state flag). The strips are
    # part of the subject: the same kind on other strips is another condition, so it is new,
    # and the base condition that the side trim does not have shows as `without:`. The same
    # strips with another number are one condition.
    def stall(strips: str, number: float) -> HealthLine:
        return SECTION_STALL_KIND.line(
            f"front_foil strips {strips}: incidence {number:g} deg past the stall of the table",
            subject=("front_foil", strips), number=number)

    base = (stall("3, 4", 1.0),)
    other_strips = (stall("5, 6", 1.0),)
    other_number = (stall("3, 4", 2.0),)
    result = _record({"base": base, "mass_kg +0.01": other_strips,
                      "mass_kg -0.01": other_number, "mass_kg +0.02": base,
                      "mass_kg -0.02": base})
    assert _health_block(result) == [
        "health lines of the base trim:", f"  {base[0].text}",
        "health lines of the side trims that differ from those of the base trim:",
        "  mass_kg +0.01 (mass_kg=70.2):", f"    {other_strips[0].text}",
        f"    without: {base[0].text}"]
    with pytest.raises(TypeError, match="HealthLine"):
        _record({"base": ("a text",)})  # type: ignore[dict-item]


def test_two_fractions_give_two_side_labels():
    # Re-review of Task 9, m1: the label holds each digit of the fraction. Review of Task 12,
    # I-2: two fractions that differ after the 6th significant digit (`:g` keeps 6).
    label = sensitivity_module.side_label
    assert label("mass_kg", 0.01, +1) == "mass_kg +0.01"
    assert label("mass_kg", 0.02, -1) == "mass_kg -0.02"
    assert label("mass_kg", 0.01000001, +1) == "mass_kg +0.01000001"
    assert label("mass_kg", 0.01000001, -1) == "mass_kg -0.01000001"
    assert format(0.01000001, "g") == format(0.01, "g")  # the old form gave one label
