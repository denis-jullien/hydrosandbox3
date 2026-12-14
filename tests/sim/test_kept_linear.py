"""The kept linear model (stage 4, Task 5; rulings Y3, Y10, Y16, Y18).

A simulator with a store (`hs.build(..., store=)`) keeps the linear model of a trim under the key
of its trim (`sim.kept.trim_key`, ruling Y10): the model reads the trim and no law of an
actuator. A second `sim.linear_model(trim)` reads it back with no march; a simulator with
another time constant of an actuator gets it too; another mass does not.

The tests use the GPU (Warp): the reference boat of `tests/trim_craft.py` (session fixtures of
`tests/sim/conftest.py`), the craft S of `tests/k0.py`, the boat with one actuator on its two
flaps (`tests/sim/test_shared_actuator.py`), and in the slow part the MiniPOC craft file.
"""

import dataclasses
import json
import math
import time
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from k0 import (
    CountingStore,
    boat_trim,
    minipoc,
    minipoc_trim,
    remade,
    small_craft,
    small_solve,
    with_actuator,
)
from trim_craft import Linear, Solved, TrimSetup

import hydrosandbox as hs
from hydrosandbox.definition.craft import command_map_of
from hydrosandbox.health import Kind
from hydrosandbox.sim import linear as linear_module
from hydrosandbox.sim import linearize as linearize_module
from hydrosandbox.sim.kept import (
    LINEAR_KIND,
    TRIM_KIND,
    _read_back,  # pyright: ignore[reportPrivateUsage]
    keep_linear,
    kept_linear,
    linear_arrays,
    linear_from,
    trim_arrays,
    trim_from,
    trim_key,
)
from hydrosandbox.sim.linear import LinearModel
from hydrosandbox.sim.trim import problem_of
from hydrosandbox.store import Store

pytestmark = pytest.mark.gpu

FIELDS = ("a", "b", "eigenvalues", "states", "inputs", "health", "health_lines", "made_by")


def _bits(value: object) -> object:
    """A form of `value` that compares the bits of each number, the order of each mapping and
    the class, the text and the unit of each handle (a unit is not in `==`)."""
    if isinstance(value, np.ndarray):
        return (str(value.dtype), value.shape, value.tobytes(), value.flags.writeable)
    if isinstance(value, hs.Signal | hs.Control | hs.Quantity):
        return (type(value).__name__, str(value), value.unit)
    if isinstance(value, Mapping):
        return [(k, _bits(v)) for k, v in cast(Mapping[object, object], value).items()]
    if isinstance(value, tuple | list):
        return [_bits(v) for v in cast(tuple[object, ...], value)]
    return value


def assert_same_model(one: LinearModel, two: LinearModel) -> None:
    for name in FIELDS:
        assert _bits(getattr(one, name)) == _bits(getattr(two, name)), name


KEPT = {"a", "b", "eigenvalues", "states", "inputs", "health_lines"}
"""The fields of a linear model that `linear_arrays` keeps."""

NOT_KEPT = {"made_by": "the made_by of the trim that asks (the key holds it)"}
"""The fields of a linear model that are not kept, with the reason."""


def test_each_field_of_a_linear_model_is_kept_or_named() -> None:
    # A new field of `LinearModel` fails here until it is kept or named (the drift guard of
    # the review of Task 4, m1).
    assert {item.name for item in dataclasses.fields(LinearModel)} == KEPT | set(NOT_KEPT)


def _no_model(*args: object, **kwargs: object) -> None:
    raise AssertionError("a kept linear model makes no Jacobian and no model")


def _solve(sim: hs.Simulator, craft: hs.Craft) -> hs.Trim:
    pins, ties = boat_trim(craft)
    return sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)


def test_a_linear_model_is_made_one_time_and_read_back_with_the_same_bits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "craft").mkdir()
    craft = small_craft(tmp_path / "craft")
    solve = small_solve("warp")
    made = hs.mesh(craft, solve)
    store = CountingStore(tmp_path / "kept")
    sim = hs.build(craft, made, solve, store=store)
    trim = _solve(sim, craft)
    start = time.perf_counter()
    first = sim.linear_model(trim)
    new_s = time.perf_counter() - start
    assert store.counts[LINEAR_KIND] == 1
    # A model of a simulator with no store has the same bits as a kept one: the validation
    # tests of K0 (`test_k0.py`, each edit with the linear model) and of the MiniPOC below.
    # Ruling Y10: B with another time constant reads the trim and the model of A.
    actuator = craft.actuators[0]
    craft_b = with_actuator(craft, actuator.name, time_constant_s=actuator.time_constant_s * 2.0)
    sim_b = hs.build(craft_b, made, solve, store=store)
    trim_b = _solve(sim_b, craft_b)
    with monkeypatch.context() as patch:
        patch.setattr(linearize_module, "linearize", _no_model)
        patch.setattr(linear_module, "linear_model", _no_model)
        start = time.perf_counter()
        second = sim.linear_model(trim)
        memory_s = time.perf_counter() - start
        model_b = sim_b.linear_model(trim_b)
        other = hs.build(craft, made, solve, store=Store(tmp_path / "kept"))
        start = time.perf_counter()
        disk = other.linear_model(trim)                # it adopts the trim (ruling Y19)
        disk_s = time.perf_counter() - start
    print(f"S: a new linear model {new_s:.2f} s, a read from memory {1e3 * memory_s:.2f} ms, "
          f"from disk {1e3 * disk_s:.2f} ms")
    assert store.counts[LINEAR_KIND] == 1 and store.counts[TRIM_KIND] == 1
    for model in (second, model_b, disk):
        assert model is not first
        assert_same_model(model, first)
    # The inputs are the signals of the command map of the craft that asks.
    signals = [thing.speed if isinstance(thing, hs.Propeller) else thing.angle
               for entry in command_map_of(craft_b) for thing in entry.things]
    assert all(item in signals for item in model_b.inputs)
    # Another mass: another trim, another key, and no kept model for it (`linear_model` reads
    # the store by `kept_linear` and makes a model only when it finds none).
    mass = remade(craft, body=dataclasses.replace(craft.body, mass_kg=craft.body.mass_kg + 1.0))
    sim_m = hs.build(mass, made, solve, store=store)
    trim_m = _solve(sim_m, mass)
    assert trim_key(trim_m.made_by, trim_m.case) != trim_key(trim.made_by, trim.case)
    assert kept_linear(store, trim_m) is None
    assert store.counts[LINEAR_KIND] == 1 and store.counts[TRIM_KIND] == 2


def test_the_entry_names_the_craft_and_the_trim_and_the_record_holds_states_inputs_lines(
    boat: TrimSetup, boat_solved: Solved, boat_model: hs.LinearModel, tmp_path: Path
) -> None:
    trim = boat_solved.trim
    keep_linear(Store(tmp_path), trim, boat_model)
    (entry,) = Store(tmp_path).records(LINEAR_KIND)
    assert entry.key == trim_key(trim.made_by, trim.case)
    assert entry.craft == boat.craft.name and dict(entry.made_by) == dict(trim.made_by)
    assert entry.label == f"linear model of {trim.case.label}"
    kept = json.loads((tmp_path / LINEAR_KIND / f"{entry.key}.json").read_text())
    kept.pop("entry")
    assert kept == {"states": [f"quantity:{state.name}" for state in boat_model.states],
                    "inputs": [f"signal:{item}" for item in boat_model.inputs],
                    "health_lines": [line.document() for line in boat_model.health_lines]}
    back = kept_linear(Store(tmp_path), trim)
    assert back is not None
    assert_same_model(back, boat_model)
    assert kept_linear(None, trim) is None             # ruling Y18: no store, no read


@pytest.mark.parametrize("owner", ["trim", "jacobian", "linear model"])
def test_a_trim_a_jacobian_and_a_linear_model_refuse_a_text_as_a_health_line(
    owner: str, boat_solved: Solved, boat_linear: Linear, boat_model: hs.LinearModel
) -> None:
    # Design 19.46: the constructors take records (`health.health_records`); a text is a
    # `TypeError` that says what to give.
    made = {"trim": boat_solved.trim, "jacobian": boat_linear.jac, "linear model": boat_model}
    with pytest.raises(TypeError, match=r"is a HealthLine \(make one with"):
        dataclasses.replace(made[owner], health_lines=("a text",))


def test_a_model_with_the_height_state_goes_through_the_disk_with_its_bits(
    boat_solved: Solved, boat_model: hs.LinearModel, tmp_path: Path
) -> None:
    # Stage 5 decisions, task 2: with a free surface the model has nine states, the height last.
    # A nine-state model made by hand (no march) on the trim of the boat goes through the disk
    # of a store and comes back with the same bits and the same handles.
    trim = boat_solved.trim
    states = (*linear_module.STATES, hs.flight.height)
    rng = np.random.default_rng(9)
    a, b = rng.normal(size=(9, 9)), rng.normal(size=(9, len(boat_model.inputs)))
    model = LinearModel(states=states, inputs=boat_model.inputs, a=a, b=b,
                        eigenvalues=np.linalg.eigvals(a).astype(np.complex128),
                        made_by=trim.made_by,
                        health_lines=(Kind("a_test_line").line("one line"),))
    keep_linear(Store(tmp_path), trim, model)
    back = kept_linear(Store(tmp_path), trim)
    assert back is not None
    assert_same_model(back, model)
    assert back.states[-1] is hs.flight.height
    assert back.a_of(hs.flight.height, hs.flight.pitch) == model.a_of(hs.flight.height,
                                                                     hs.flight.pitch)


def _through_json(record: Mapping[str, object]) -> dict[str, object]:
    """`record` written as strict JSON and read again (the form of the store on disk)."""
    return json.loads(json.dumps(record, allow_nan=False))


def test_a_kept_trim_and_a_kept_model_give_their_records_back(
    boat_solved: Solved, boat_model: hs.LinearModel
) -> None:
    # Design 19.46, D6: a kept trim and a kept linear model store the document of each health
    # line, and the read makes the records again: the kind, the text, the subject (with a comma
    # and a quote), the origin and the number (finite, infinite, nan, none). A nan number is
    # None in the document (ruling H15), so it reads back as None. `number` is not part of `==`
    # (ruling H1): the numbers are compared by the text of their line. An old kept record with
    # texts and no records is a miss, not an error.
    trim = boat_solved.trim
    lines = (Kind("a_test_line").line("a finite number", subject=("a, b", 'a "quote"'),
                                      number=0.25),
             Kind("a_test_line").line("an infinite number", subject=("c",), number=math.inf),
             Kind("a_test_line").line("a nan number", subject=("d",), number=math.nan),
             Kind("a_test_fault", fault=True).line("no number"))
    made = dataclasses.replace(trim, health_lines=lines)
    model = dataclasses.replace(boat_model, health_lines=lines)
    arrays, record = trim_arrays(made)
    model_arrays, model_record = linear_arrays(model)
    back = trim_from(arrays, _through_json(record), problem_of(trim), trim.case)
    model_back = linear_from(model_arrays, _through_json(model_record), trim)
    for found in (back, model_back):
        assert found.health_lines == lines
        assert {line.text: line.number for line in found.health_lines} == {
            "a finite number": 0.25, "an infinite number": math.inf, "a nan number": None,
            "no number": None}
        assert found.health == made.health == model.health
    old = {**{k: v for k, v in record.items() if k != "health_lines"}, "health": list(made.health)}
    assert _read_back(lambda: trim_from(arrays, old, problem_of(trim), trim.case)) is None
    old_model = {**{k: v for k, v in model_record.items() if k != "health_lines"},
                 "health": list(model.health)}
    assert _read_back(lambda: linear_from(model_arrays, old_model, trim)) is None


def test_the_input_of_a_command_of_two_things_comes_back_as_a_tuple(tmp_path: Path) -> None:
    # One actuator on the two flaps of the boat (`test_shared_actuator.py`): the input of its
    # command is the pair of the two flap angles. A model with the inputs of this craft, made by
    # hand (no march), goes through the disk of a store.
    boat = hs.reference_boat()
    port, stbd = boat.thing("flap_port", hs.Flap), boat.thing("flap_stbd", hs.Flap)
    actuators = [hs.FirstOrder("flaps", [port, stbd], 0.05),
                 *(a for a in boat.actuators if a.name not in ("flap_port", "flap_stbd"))]
    craft = hs.Craft("shared", list(boat.parts), body=boat.body, actuators=actuators)
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=Store(tmp_path))
    pins = {hs.flight.speed: 6.0, hs.Control("flaps_cmd"): 0.0,
            craft.thing("yaw", hs.Joint).command: 0.0}
    trim = sim.trim_problem(motion=hs.STRAIGHT).solve(pins)
    inputs = ((port.angle, stbd.angle), craft.thing("rake", hs.Joint).angle)
    rng = np.random.default_rng(5)
    a, b = rng.normal(size=(8, 8)), rng.normal(size=(8, 2))
    model = LinearModel(states=linear_module.STATES, inputs=inputs, a=a, b=b,
                        eigenvalues=np.linalg.eigvals(a).astype(np.complex128), made_by=trim.made_by,
                        health_lines=(Kind("a_test_line").line("one line"),))
    keep_linear(Store(tmp_path), trim, model)
    back = kept_linear(Store(tmp_path), trim)
    assert back is not None
    assert_same_model(back, model)
    assert isinstance(back.inputs[0], tuple) and not isinstance(back.inputs[1], tuple)
    assert back.b_of(hs.flight.heave, port.angle) == model.b_of(hs.flight.heave, port.angle)


@pytest.mark.validation_slow
def test_the_linear_model_of_the_minipoc_from_a_trim_read_back_has_the_same_bits(
    tmp_path: Path
) -> None:
    # Ruling Y3 on the MiniPOC craft file: the linear model made from a trim read back from the
    # disk by a second store has the bits of the model made from the trim before it was kept.
    # Then a read of the kept model.
    craft, solve = minipoc()
    made = hs.mesh(craft, solve)
    pins, ties = minipoc_trim(craft)
    sim_a = hs.build(craft, made, solve, store=Store(tmp_path))
    trim_a = sim_a.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)
    start = time.perf_counter()
    model_a = sim_a.linear_model(trim_a)
    new_s = time.perf_counter() - start
    store = CountingStore(tmp_path)                    # an empty memory
    sim_b = hs.build(craft, made, solve, store=store)
    trim_b = sim_b.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)
    assert trim_b is not trim_a and store.counts[TRIM_KIND] == 0
    # The model of the trim read back, made by a simulator with no store (it adopts the trim).
    start = time.perf_counter()
    model_b = hs.build(craft, made, solve).linear_model(trim_b)
    again_s = time.perf_counter() - start
    assert_same_model(model_b, model_a)
    start = time.perf_counter()
    read = sim_b.linear_model(trim_b)
    read_s = time.perf_counter() - start
    assert store.counts[LINEAR_KIND] == 0
    assert_same_model(read, model_a)
    key = trim_key(trim_a.made_by, trim_a.case)
    size = {end: (tmp_path / LINEAR_KIND / f"{key}{end}").stat().st_size
            for end in (".npz", ".json")}
    print(f"MiniPOC: a new linear model {new_s:.2f} s, again from the trim read back "
          f"{again_s:.2f} s, a read from disk {1e3 * read_s:.2f} ms; on disk {size} bytes")
