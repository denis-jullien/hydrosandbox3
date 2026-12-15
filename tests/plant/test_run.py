"""The run record of the plant (`hydrosandbox.plant.run`): the refusals of `Run`, `load_run`
and the run file of the MiniPOC (`vessels/minipoc/plant.py`; ROS node design 5.1 and 9).

The tests of `Run` use the frozen typed MiniPOC of `tests/trim_craft.py` (no store) and one trim
of it for the whole module. The files of `load_run` build the coarse reference boat. The test
of the run file of the MiniPOC needs the kept drag tables: it runs only when `HS_STORE` names the
folder of a store that has them (mark `plant_run`).
"""

import dataclasses
import math
import os
from pathlib import Path

import numpy as np
import pytest
from a121_golden import depth_filter
from trim_craft import minipoc_craft, solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import TRUTH_NAMES, ControlEntry, Run, StateEntry, load_run

pytestmark = pytest.mark.gpu

ROOT = Path(__file__).parents[2]
RUN_FILE = ROOT / "vessels" / "minipoc" / "plant.py"


@pytest.fixture(scope="module")
def made() -> tuple[hs.Simulator, hs.Trim]:
    """The simulator and the trim of the frozen typed MiniPOC."""
    setup = minipoc_craft()
    return setup.sim, solve(setup).trim


def _controls(sim: hs.Simulator) -> tuple[ControlEntry, ...]:
    return tuple(ControlEntry(control.name) for control in sim.craft.controls())


def test_run_takes_the_truth_the_things_and_each_control(made):
    sim, trim = made
    things = tuple(StateEntry(str(t.speed if isinstance(t, hs.Propeller) else t.angle))
                   for t in sim.craft.things())
    run = Run(sim, trim, states=(*(StateEntry(name) for name in TRUTH_NAMES), *things),
              controls=_controls(sim))
    assert len(run.states) == 13 + len(things)
    assert run.controller_period_s == 0.05
    assert run.sea is None
    assert Run(sim, trim).controls == ()


def test_run_refuses_a_trim_of_another_simulator(made):
    sim, trim = made
    other = dataclasses.replace(trim, made_by={**trim.made_by, "craft": "0" * 16})
    with pytest.raises(InvalidDefinition, match="trim .*another simulator"):
        Run(sim, other)


@pytest.mark.parametrize("period_s", [0.0123, 0.0, -0.05, math.nan, math.inf])
def test_run_refuses_a_controller_period_that_is_no_whole_count_of_steps(made, period_s):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="controller_period_s"):
        Run(sim, trim, controller_period_s=period_s)


def test_run_takes_a_controller_period_of_one_step(made):
    sim, trim = made
    assert Run(sim, trim, controller_period_s=sim.solve.dt_s).controller_period_s == sim.solve.dt_s


def test_run_refuses_more_than_32_states(made):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="33 states.*at most 32"):
        Run(sim, trim, states=(StateEntry("north_m"),) * 33)


def test_run_refuses_more_than_8_controls(made):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="9 controls.*at most 8"):
        Run(sim, trim, controls=(*_controls(sim), ControlEntry("flap_port_cmd")))


@pytest.mark.parametrize("source", ["speed_ms", "flap_port.speed", "prop_port.angle",
                                    "no_thing.angle", "flap_port.rate"])
def test_run_refuses_an_unknown_source(made, source):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match=f"source {source!r}"):
        Run(sim, trim, states=(StateEntry("north_m"), StateEntry(source)))


def test_run_refuses_an_unknown_control(made):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="control 'flap_cmd'"):
        Run(sim, trim, controls=(*_controls(sim)[:-1], ControlEntry("flap_cmd")))


def test_run_refuses_a_control_named_two_times(made):
    sim, trim = made
    controls = _controls(sim)
    with pytest.raises(InvalidDefinition, match=f"{controls[0].control!r} .*two times"):
        Run(sim, trim, controls=(*controls[:-1], controls[0]))


def test_run_refuses_controls_that_do_not_name_each_control_of_the_craft(made):
    sim, trim = made
    controls = _controls(sim)
    with pytest.raises(InvalidDefinition, match=f"do not name .*{controls[-1].control}"):
        Run(sim, trim, controls=controls[:-1])


BOAT_RUN = """
from trim_craft import boat_craft, coarse_boat_solve, solve
from hydrosandbox.plant import Run

def made():
    setup = boat_craft(settings=coarse_boat_solve("none"))
    return Run(setup.sim, solve(setup).trim, controller_period_s=0.045)
"""


@pytest.mark.parametrize("tail", ["run = made()\n", "run = made\n"])
def test_load_run_gives_the_run_of_a_file(tmp_path, tail):
    file = tmp_path / "boat_run.py"
    file.write_text(BOAT_RUN + tail)
    run = load_run(file)
    assert isinstance(run, Run)
    assert run.controller_period_s == 0.045
    assert run.simulator.craft.name == hs.reference_boat().name


@pytest.mark.parametrize(("name", "text", "match"), [
    ("missing.py", None, "there is no file"),
    ("run.txt", "run = 1\n", "is not a Python file"),
    ("no_run.py", "x = 1\n", "has no name `run`"),
    ("wrong_value.py", "run = 3\n", "`run` is a int"),
    ("wrong_result.py", "def run():\n    return 'a'\n", r"run\(\) gives a str"),
    ("needs_argument.py", "def run(p):\n    return p\n", "TypeError"),
    ("fails.py", "raise RuntimeError('the trim does not converge')\n",
     "RuntimeError: the trim does not converge"),
    ("bad_syntax.py", "run = (\n", "SyntaxError"),
])
def test_load_run_names_the_file_in_each_refusal(tmp_path, name, text, match):
    file = tmp_path / name
    if text is not None:
        file.write_text(text)
    with pytest.raises(InvalidDefinition, match=match) as caught:
        load_run(file)
    assert str(file) in caught.value.message
    assert caught.value.data["file"] == str(file)


def test_load_run_keeps_the_class_of_an_error_of_hydrosandbox(tmp_path):
    file = tmp_path / "unknown.py"
    file.write_text("from hydrosandbox.errors import UnknownKeys\nraise UnknownKeys('no x')\n")
    with pytest.raises(hs.UnknownKeys, match="no x") as caught:
        load_run(file)
    assert str(file) in caught.value.message


def test_the_minipoc_run_file_refuses_with_no_store(monkeypatch):
    monkeypatch.delenv("HS_STORE", raising=False)
    with pytest.raises(InvalidDefinition, match="set the environment variable HS_STORE") as caught:
        load_run(RUN_FILE)
    assert str(RUN_FILE) in caught.value.message


@pytest.mark.plant_run
@pytest.mark.skipif("HS_STORE" not in os.environ,
                    reason="needs HS_STORE: the folder of a store with the kept drag tables")
def test_the_minipoc_run_file_loads_and_its_trim_holds_10_steps():
    run = load_run(RUN_FILE)
    sim = run.simulator
    assert len(run.states) == 13 + len(sim.craft.things())
    assert {entry.control for entry in run.controls} == {c.name for c in sim.craft.controls()}
    assert sim.sensors is not None
    width = next(model.echo_width_m for model in sim.sensors.models
                 if isinstance(model, hs.A121Model))
    weights = depth_filter().astype(np.float64)
    offsets = (np.arange(weights.size) - weights.size // 2) * 0.01
    golden = math.sqrt((0.080 / (2.0 * math.sqrt(2.0 * math.log(2.0)))) ** 2
                       + float(np.sum(weights * offsets**2)))
    assert width == golden  # the run file computes the width of tests/sensors/test_a121.py
    state, command = sim.state(run.trim), sim.command(run.trim)
    names: set[str] = set()
    for _ in range(10):
        out = sim.advance(state, command)
        assert out.stepped, out.health
        names.update(sample.sensor for sample in out.samples)
    assert names == {"radar_a", "radar_b", "imu"}
