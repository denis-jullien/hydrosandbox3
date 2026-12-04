"""The kept trim (stage 4, Task 4; rulings Y3, Y16, Y17, Y18, Y19).

A trim of a simulator with a store (`hs.build(..., store=)`) is kept under the key of its ids and
its case (`sim.kept.trim_key`): its solution, its loads and the settled state of the flow, as
host arrays. A solve of the same case reads it back and makes no step; the trim read back holds a
state of the simulator that asks, with the same bits. A trim of another simulator with the same
ids is adopted (Y19).

The tests with a simulator use the GPU (Warp): the reference boat of `tests/trim_craft.py`
(session fixtures of `tests/sim/conftest.py`), the craft S of `tests/k0.py`, and the coarse S of
the probe of the task (`coarse_s`: two chordwise rings and 3 strips at least on each lifting part,
`hs.mesh_unchecked`; a trim of it takes about 16 s on the reference engine). The tests that solve
on the reference engine have the mark `reference_slow`.
"""

import dataclasses
import json
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
import pytest
from k0 import CountingStore, boat_trim, digests, linear_values, small_craft, small_solve
from trim_craft import Counting, Solved, TrimSetup

import hydrosandbox as hs
from hydrosandbox.mesh.solve import ENGINES
from hydrosandbox.sim.kept import TRIM_KIND, trim_key
from hydrosandbox.sim.trim import Trim, TrimProblem, context_of, flow_state_of, problem_of
from hydrosandbox.store import Store
from tests.baseline import adapter, record

ROOT = Path(__file__).resolve().parents[2]
PITCH = hs.flight.pitch


# Helpers.


def coarse_s(folder: Path, engine: Literal["warp", "reference"]) -> tuple[hs.Craft, hs.Solve,
                                                                        hs.Mesh]:
    """The coarse S of the probe: the craft S (`small_craft`, its STL in `folder`) with
    `PartMesh(2, max_ring_aspect=8.0, least_strips=3)` on each lifting part (28 rings), its mesh
    made with no gate (`hs.mesh_unchecked`)."""
    craft = small_craft(folder)
    parts = {p.name: hs.PartMesh(2, max_ring_aspect=8.0, least_strips=3)
             for p in craft.lifting_parts()}
    solve = small_solve(engine).with_(parts=parts)
    return craft, solve, hs.mesh_unchecked(craft, solve)


def _bits(value: object) -> object:
    """A form of `value` that compares the bits of each float and the order of each mapping."""
    if isinstance(value, np.ndarray):
        return (str(value.dtype), value.shape, value.tobytes(), value.flags.writeable)
    if isinstance(value, float):
        return np.float64(value).tobytes()
    if isinstance(value, hs.TrimCase):
        return value.document()
    if isinstance(value, Mapping):
        items = cast(Mapping[object, object], value).items()
        return [(_handle(k), _bits(v)) for k, v in items]
    if isinstance(value, tuple | list):
        return [_bits(v) for v in cast(tuple[object, ...], value)]
    if isinstance(value, hs.Signal | hs.Control | hs.Quantity):
        return _handle(value)
    return value


def _handle(key: object) -> object:
    """A handle with its class, its text and its unit (a unit is not in `==`)."""
    if isinstance(key, hs.Signal | hs.Control | hs.Quantity):
        return (type(key).__name__, str(key), key.unit)
    return key


def assert_same_trim(one: Trim, two: Trim) -> None:
    """Each field of the two trims is equal, by bits and in order (the flow state and the problem
    are compared by the caller)."""
    for field in dataclasses.fields(Trim):
        if field.name in ("_flow_state", "_problem"):
            continue
        assert _bits(getattr(one, field.name)) == _bits(getattr(two, field.name)), field.name
    assert one.case == two.case and dict(one.made_by) == dict(two.made_by)


def host_of(trim: Trim) -> tuple[dict[str, Any], dict[str, Any]]:
    """The host form of the settled flow state of `trim`, by the engine of its problem."""
    return context_of(problem_of(trim)).engine.host_state(flow_state_of(trim))


def assert_same_state(one: Trim, two: Trim) -> None:
    arrays_one, record_one = host_of(one)
    arrays_two, record_two = host_of(two)
    assert record_one == record_two
    assert sorted(arrays_one) == sorted(arrays_two)
    for name, array in arrays_one.items():
        other = arrays_two[name]
        assert (array.dtype, array.shape, array.tobytes()) == (
            other.dtype, other.shape, other.tobytes()), name


def counted(sim: hs.Simulator, ties: Any = None) -> tuple[TrimProblem, Counting]:
    """The trim problem of `sim` with an engine seam that counts the steps (`Counting`)."""
    problem = sim.trim_problem(motion=hs.STRAIGHT, ties=ties)
    counting = Counting(context_of(problem).engine)
    context = dataclasses.replace(context_of(problem), engine=counting)
    return TrimProblem(context, hs.STRAIGHT, ties), counting


def with_store(setup: TrimSetup, store: Store) -> hs.Simulator:
    """The simulator of `setup` built again with `store`."""
    return hs.build(setup.craft, setup.sim.mesh, setup.sim.solve, store=store)


def march_digests(sim: hs.Simulator, craft: hs.Craft, trim: Trim) -> dict[str, object]:
    """The state of `trim` (`sim.state`) and 5 steps of `advance` with its command held: the
    digests of `record._march`."""
    found: dict[str, Any] = {}
    record._march(found, "march", adapter.neutral_names(craft), sim, craft, trim,  # pyright: ignore[reportPrivateUsage]
                  lambda base: base, 5, (5,))
    return digests(found)


# 1. A kept trim is read back with the same bits.


@pytest.mark.gpu
def test_a_trim_solved_two_times_with_one_store_is_made_one_time(
    boat: TrimSetup, boat_solved: Solved, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    sim = with_store(boat, store)
    first = sim.trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    assert store.counts[TRIM_KIND] == 1
    problem, counting = counted(sim)
    start = time.perf_counter()
    second = problem.solve(boat.pins)
    print(f"read {1e3 * (time.perf_counter() - start):.1f} ms against a trim of "
          f"{boat_solved.wall_s:.2f} s")
    assert counting.steps == 0 and store.counts[TRIM_KIND] == 1
    assert_same_trim(second, first)
    assert_same_trim(second, boat_solved.trim)        # and the trim of a simulator with no store
    assert_same_state(second, first)
    assert second.case is not first.case and second.case == first.case


@pytest.mark.gpu
def test_a_simulator_with_no_store_solves_each_time(boat: TrimSetup) -> None:
    # Ruling Y18: a simulator with no store keeps nothing.
    for _ in range(2):
        problem, counting = counted(boat.sim)
        problem.solve(boat.pins)
        assert counting.steps > 0


@pytest.mark.gpu
def test_a_simulator_under_the_code_id_no_source_keeps_no_trim(
    boat: TrimSetup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ruling Y16: under the code id "no-source" the store keeps nothing, so a second solve of
    # the same case marches again (review of Task 4, m4).
    from hydrosandbox import store as store_module
    from hydrosandbox._version import NO_SOURCE
    from hydrosandbox.sim import simulator

    monkeypatch.setattr(simulator, "code_id", lambda: NO_SOURCE)
    monkeypatch.setattr(store_module, "code_id", lambda: NO_SOURCE)
    store = CountingStore(tmp_path)
    sim = with_store(boat, store)
    for count in (1, 2):
        problem, counting = counted(sim)
        trim = problem.solve(boat.pins)
        assert trim.made_by["code"] == NO_SOURCE
        assert counting.steps > 0 and store.counts[TRIM_KIND] == count
    assert not (tmp_path / TRIM_KIND).exists() or not any((tmp_path / TRIM_KIND).iterdir())
    assert store.records(TRIM_KIND) == ()


@pytest.mark.gpu
def test_a_second_store_on_the_folder_reads_the_trim_from_disk(
    boat: TrimSetup, boat_solved: Solved, tmp_path: Path
) -> None:
    first = with_store(boat, Store(tmp_path)).trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    files = sorted(path.name for path in (tmp_path / TRIM_KIND).iterdir())
    key = trim_key(first.made_by, first.case)
    assert files == [f"{key}.json", f"{key}.npz"]
    size = (tmp_path / TRIM_KIND / f"{key}.npz").stat().st_size
    print(f"a kept trim of the boat: {size} bytes")
    store = CountingStore(tmp_path)                    # an empty memory
    problem, counting = counted(with_store(boat, store))
    second = problem.solve(boat.pins)
    assert counting.steps == 0 and store.counts[TRIM_KIND] == 0
    assert_same_trim(second, boat_solved.trim)
    assert_same_state(second, first)


@pytest.mark.gpu
def test_the_trim_read_back_holds_a_state_of_the_simulator_that_asks(
    boat: TrimSetup, boat_solved: Solved, tmp_path: Path
) -> None:
    sim_a = with_store(boat, Store(tmp_path))
    first = sim_a.trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    sim_b = with_store(boat, Store(tmp_path))
    second = sim_b.trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    assert context_of(problem_of(second)).engine is sim_b._engine  # pyright: ignore[reportPrivateUsage]
    assert flow_state_of(second) is not flow_state_of(first)
    # The state and 5 steps of `advance` from the trim read back give the bits of the same from
    # the trim of a simulator with no store.
    cold = march_digests(boat.sim, boat.craft, boat_solved.trim)
    assert march_digests(sim_b, boat.craft, second) == cold
    assert march_digests(sim_a, boat.craft, first) == cold


@pytest.mark.parametrize("engine", ["reference", pytest.param("warp", marks=pytest.mark.gpu)])
def test_the_host_form_of_a_state_holds_every_part(engine: str) -> None:
    """`host_state` and `state_from_host` of each engine: a new state (no step: no lead, no
    geometry, no inverse on the reference engine; no angles and no poses on Warp) and a state
    after 3 steps come back with the same bits, and a step of the state read back gives the
    bits of a step of the state that was kept. The reference engine runs the small wing of
    `tests/sim/test_engine_seam.py` with a flap angle (a step of the boat there costs 0.5 s)."""
    from hydrosandbox.validation.wings import rectangular

    if engine == "reference":
        vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=4, spanwise=8,
                                   speed_ms=6.0, flap_chord_ratio=0.3)
        sim = hs.build(vessel, hs.mesh(vessel, plan), plan.with_(engine="reference"))
        angles = {vessel.thing("flap", hs.Flap).angle: 0.01}
    else:
        vessel, plan = hs.reference_boat(), hs.Solve(dt_s=0.005, reference_speed_ms=6.0,
                                                     speed_range_ms=(4.0, 10.0))
        sim = hs.build(vessel, hs.mesh(vessel, plan), plan)
        angles = {vessel.thing("rake", hs.Joint).angle: 0.01,
                  vessel.thing("flap_port", hs.Flap).angle: 0.02}
    run = sim._engine  # pyright: ignore[reportPrivateUsage]
    nu = np.array([6.0, 0.0, 0.1, 0.0, 0.0, 0.0])
    state = run.new_state()
    arrays, kept = run.host_state(state)
    flags = {"reference": {"lead": False, "moved": False, "inverse": False},
             "warp": {"last_angles": [], "last_poses": False}}[engine]
    assert {name: kept[name] for name in flags} == flags and kept["steps_done"] == 0
    for _ in range(3):
        run.step(state, nu, angles)
    arrays, kept = run.host_state(state)
    json.loads(json.dumps(kept))                       # a plain record
    assert all(kept[name] for name in flags), kept     # each part is there after a step
    back = run.state_from_host(arrays, kept)
    assert back is not state and type(back) is type(state)
    again, kept_again = run.host_state(back)
    assert kept_again == kept and kept["steps_done"] == 3
    assert sorted(again) == sorted(arrays)
    for name, array in arrays.items():
        assert (array.dtype, array.shape, array.tobytes()) == (
            again[name].dtype, again[name].shape, again[name].tobytes()), name
    one, two = run.step(state, nu, angles), run.step(back, nu, angles)
    assert one.part_wrench is not None and two.part_wrench is not None
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    assert one.strip_force_n is not None and two.strip_force_n is not None
    assert one.strip_force_n.tobytes() == two.strip_force_n.tobytes()


NOT_STATE = {
    "reference": {},
    "warp": {
        "engine": "the engine that asks: a state read back is a state of its engine",
        "arrays": "the holder of the device arrays: each array of it is an item here",
        "wake": "the holder of the wake buffer: each array of it is an item here",
        "wake_part": "a constant of the layout (`wake_buffer`)",
        "wake_flags": "work data: each launch writes it before it reads it",
        "wake_capacity": "an int of the build (the solve ids)",
        "wake_strips": "an int of the layout",
    },
}
"""The items of a flow state of each engine that `host_state` does not hold, each with the
reason: not state. A new item of a state class fails the test below until it is kept or named
here (review of Task 4, m1)."""


@pytest.mark.parametrize("engine", ["reference", pytest.param("warp", marks=pytest.mark.gpu)])
def test_the_host_form_holds_each_item_of_the_state_classes(engine: str) -> None:
    """Each item of the state classes of the engine is in the host form of a state after 3
    steps, or is in `NOT_STATE`. Reference: the fields of `FlowState` (`moved_<field>` for each
    field of `Geometry`; `inverse_joints`, `inverse_offset` and `inverse_core` are the inverse
    key). Warp: the attributes that `DeviceState.__init__` sets, the fields of `_StateArrays`
    and of `WakeBuffer` (`wake_<field>`); `pose_rotation` and `pose_position` are `last_poses`."""
    from hydrosandbox.solver.device.step import _StateArrays  # pyright: ignore[reportPrivateUsage]
    from hydrosandbox.solver.device.wake import WakeBuffer
    from hydrosandbox.solver.layout import Geometry
    from hydrosandbox.solver.reference.step import FlowState

    vessel, plan = hs.reference_boat(), hs.Solve(dt_s=0.005, reference_speed_ms=6.0,
                                                 speed_range_ms=(4.0, 10.0))
    if engine == "reference":
        from hydrosandbox.validation.wings import rectangular

        vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=4, spanwise=8,
                                   speed_ms=6.0, flap_chord_ratio=0.3)
        plan = plan.with_(engine="reference")
        angles = {vessel.thing("flap", hs.Flap).angle: 0.01}
    else:
        angles = {vessel.thing("rake", hs.Joint).angle: 0.01,
                  vessel.thing("flap_port", hs.Flap).angle: 0.02}
    run = hs.build(vessel, hs.mesh(vessel, plan), plan)._engine  # pyright: ignore[reportPrivateUsage]
    state = run.new_state()
    for _ in range(3):
        run.step(state, np.array([6.0, 0.0, 0.1, 0.0, 0.0, 0.0]), angles)
    arrays, kept = run.host_state(state)
    named: dict[str, str] = {
        **{f"moved_{item.name}": "moved" for item in dataclasses.fields(Geometry)},
        "inverse_joints": "inverse_key", "inverse_offset": "inverse_key",
        "inverse_core": "inverse_key", "pose_rotation": "last_poses",
        "pose_position": "last_poses"}
    held = {named.get(name, name) for name in (*arrays, *kept)}
    if engine == "reference":
        items = {item.name for item in dataclasses.fields(FlowState)}
        assert {f"moved_{item.name}" for item in dataclasses.fields(Geometry)} <= set(arrays)
    else:
        items = {name.removeprefix("_") for name in vars(state)}
        items |= {item.name for item in dataclasses.fields(_StateArrays)}
        items |= {f"wake_{item.name}" for item in dataclasses.fields(WakeBuffer)}
    not_state = set(NOT_STATE[engine])
    assert held.isdisjoint(not_state), held & not_state
    assert items == held | not_state, (sorted(items - held - not_state),
                                       sorted(held | not_state - items))


# 2. The key.


@pytest.mark.gpu
def test_two_pin_orders_have_one_key_and_each_trim_has_its_own_order(
    boat: TrimSetup, boat_solved: Solved, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    sim = with_store(boat, store)
    turned = dict(reversed(list(boat.pins.items())))
    other = sim.trim_problem(motion=hs.STRAIGHT).solve(turned)
    assert list(other.values)[:len(turned)] == list(turned)
    problem, counting = counted(sim)
    trim = problem.solve(boat.pins)
    assert counting.steps == 0 and store.counts[TRIM_KIND] == 1
    assert list(trim.case.pins) == list(boat.pins)
    assert_same_trim(trim, boat_solved.trim)           # its values, roles, wake in its own order
    assert list(trim.values) != list(other.values)


@pytest.mark.gpu
def test_two_tie_orders_have_one_key_and_each_trim_has_its_own_order(
    minipoc: TrimSetup, minipoc_solved: Solved, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    sim = with_store(minipoc, store)
    turned = dict(reversed(list(minipoc.ties.items())))
    other = sim.trim_problem(motion=hs.STRAIGHT, ties=turned).solve(minipoc.pins)
    problem, counting = counted(sim, minipoc.ties)
    trim = problem.solve(minipoc.pins)
    assert counting.steps == 0 and store.counts[TRIM_KIND] == 1
    assert_same_trim(trim, minipoc_solved.trim)
    tied = [h for h in trim.values if h in minipoc.ties]
    assert tied == list(minipoc.ties) and [h for h in other.values if h in turned] == list(turned)


@pytest.mark.gpu
def test_two_guesses_are_two_trims_and_another_platform_is_a_miss(
    boat: TrimSetup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = CountingStore(tmp_path)
    sim = with_store(boat, store)
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    one = problem.solve(boat.pins, guess={PITCH: 0.01})
    two = problem.solve(boat.pins, guess={PITCH: 0.02})
    assert store.counts[TRIM_KIND] == 2
    assert trim_key(one.made_by, one.case) != trim_key(two.made_by, two.case)
    problem.solve(boat.pins, guess={PITCH: 0.01})
    assert store.counts[TRIM_KIND] == 2
    # Ruling Y17: a build on another platform (a stand-in text of `platform_of`) reads no trim.
    from hydrosandbox.sim import engines

    monkeypatch.setattr(engines, "platform_of", lambda engine, device=None: "another GPU")
    other = with_store(boat, store)
    assert other.platform == "another GPU"
    problem, counting = counted(other)
    trim = problem.solve(boat.pins, guess={PITCH: 0.01})
    assert counting.steps > 0 and store.counts[TRIM_KIND] == 3
    assert trim.made_by["platform"] == "another GPU"


@pytest.mark.gpu
def test_a_trim_of_one_engine_is_not_read_by_the_other(boat: TrimSetup, tmp_path: Path) -> None:
    """The keys of the two engines differ (the engine, the platform and the flow id). The full
    test with a trim of the reference engine is `test_a_second_process_reads_the_trim`
    (`reference_slow`)."""
    store = CountingStore(tmp_path)
    trim = with_store(boat, store).trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    reference = hs.build(boat.craft, boat.sim.mesh, boat.sim.solve.with_(engine="reference"),
                         store=store)
    ids = context_of(reference.trim_problem(motion=hs.STRAIGHT)).made_by
    key = trim_key(ids, trim.case)
    assert key != trim_key(trim.made_by, trim.case)
    assert store.get(TRIM_KIND, key) is None
    assert store.get(TRIM_KIND, trim_key(trim.made_by, trim.case)) is not None


# 3. The entry and the code id.


@pytest.mark.gpu
def test_the_entry_names_the_craft_the_case_and_the_ids(boat: TrimSetup, tmp_path: Path) -> None:
    store = Store(tmp_path)
    trim = with_store(boat, store).trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    (entry,) = Store(tmp_path).records(TRIM_KIND)
    assert entry.kind == TRIM_KIND and entry.key == trim_key(trim.made_by, trim.case)
    assert entry.craft == boat.craft.name and entry.label == trim.case.label
    assert dict(entry.made_by) == dict(trim.made_by)
    kept = json.loads((tmp_path / TRIM_KIND / f"{entry.key}.json").read_text())
    kept.pop("entry")
    # No float in the record: each float is in the arrays, at full precision.
    assert not _floats(kept), _floats(kept)


def _floats(value: object, at: str = "") -> list[str]:
    """The places of the floats in the JSON data `value`."""
    if isinstance(value, float):
        return [at]
    if isinstance(value, dict):
        items = cast(dict[str, object], value).items()
        return [place for k, v in items for place in _floats(v, f"{at}/{k}")]
    if isinstance(value, list):
        return [p for i, v in enumerate(cast(list[object], value)) for p in _floats(v, f"{at}/{i}")]
    return []


# 4. Adoption (ruling Y19).


@pytest.mark.gpu
def test_a_trim_of_another_time_constant_is_adopted(
    boat: TrimSetup, boat_solved: Solved, boat_model: hs.LinearModel
) -> None:
    from k0 import with_actuator

    sim_a, trim_a = boat.sim, boat_solved.trim
    actuator = boat.craft.actuators[0]
    craft_b = with_actuator(boat.craft, actuator.name,
                            time_constant_s=actuator.time_constant_s * 2.0)
    sim_b = hs.build(craft_b, sim_a.mesh, sim_a.solve)
    state_b = sim_b.state(trim_a)
    assert state_b.made_by["actuation"] == craft_b.ids.actuation
    assert state_b._context.engine is sim_b._engine  # pyright: ignore[reportPrivateUsage]
    out = sim_b.advance(state_b, sim_b.command(trim_a), outside=sim_b.thrust_of(trim_a))
    assert out.stepped
    # The adopted trim gives the bits of a trim of B: the march and the linear model.
    trim_b = sim_b.trim_problem(motion=hs.STRAIGHT).solve(boat.pins)
    assert march_digests(sim_b, craft_b, trim_a) == march_digests(sim_b, craft_b, trim_b)
    model_b = sim_b.linear_model(trim_a)
    for name in ("a", "b", "eigenvalues", "states", "inputs", "health", "made_by"):
        assert _bits(getattr(model_b, name)) == _bits(getattr(boat_model, name)), name
    # The trim of A is not changed: its state is still of A.
    assert context_of(problem_of(trim_a)).engine is sim_a._engine  # pyright: ignore[reportPrivateUsage]


# 5. A second process.


SECOND = """
import json, sys
from pathlib import Path
root, folder, kept, out, engine, which = sys.argv[1:7]
sys.path[:0] = [root, root + "/tests", root + "/tests/sim"]
import hydrosandbox as hs
from k0 import CountingStore, boat_trim, digests, linear_values, small_craft, small_solve
from test_kept_trim import coarse_s
store = CountingStore(Path(kept))
if which == "s":
    craft = small_craft(Path(folder))
    solve = small_solve(engine)
    made = hs.mesh(craft, solve)
else:
    craft, solve, made = coarse_s(Path(folder), engine)
sim = hs.build(craft, made, solve, store=store)
steps = []
real = sim._engine.step
sim._engine.step = lambda *args: (steps.append(1), real(*args))[1]
pins, ties = boat_trim(craft)
trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)
made_steps = len(steps)
# The model of the trim read back by a simulator with no store: not a kept model (Task 5).
cold = hs.build(craft, made, solve)
model_steps = []
real_cold = cold._engine.step
cold._engine.step = lambda *args: (model_steps.append(1), real_cold(*args))[1]
found = {}
linear_values(found, "linear_model", cold.linear_model(trim))
Path(out).write_text(json.dumps({"puts": dict(store.counts), "steps": made_steps,
                                 "model_steps": len(model_steps), "digests": digests(found)}))
"""


def _second_process(tmp_path: Path, engine: str, which: str) -> dict[str, Any]:
    out = tmp_path / "second.json"
    start = time.perf_counter()
    subprocess.run([sys.executable, "-c", SECOND, str(ROOT), str(tmp_path / "craft"),
                    str(tmp_path / "kept"), str(out), engine, which],
                   check=True, cwd=ROOT, timeout=3600)
    print(f"second process: {time.perf_counter() - start:.1f} s")
    return json.loads(out.read_text())


def _first_digests(sim: hs.Simulator, trim: Trim) -> dict[str, object]:
    found: dict[str, Any] = {}
    linear_values(found, "linear_model", sim.linear_model(trim))
    return json.loads(json.dumps(digests(found)))


@pytest.mark.gpu
def test_a_second_process_reads_the_trim_of_s_on_warp(tmp_path: Path) -> None:
    (tmp_path / "craft").mkdir()
    craft = small_craft(tmp_path / "craft")
    solve = small_solve("warp")
    store = CountingStore(tmp_path / "kept")
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=store)
    pins, ties = boat_trim(craft)
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)
    assert store.counts[TRIM_KIND] == 1
    first = _first_digests(sim, trim)
    second = _second_process(tmp_path, "warp", "s")
    assert second["steps"] == 0 and second["puts"].get(TRIM_KIND, 0) == 0
    assert second["model_steps"] > 0                   # a model made from the trim read back
    assert second["digests"] == first


@pytest.mark.reference_slow
@pytest.mark.gpu
def test_a_second_process_reads_the_trim_of_the_reference_engine(tmp_path: Path) -> None:
    """The coarse S on the reference engine: a trim of the reference engine is a miss for a
    Warp simulator on the same store, and the other way; a second process reads the trim of
    the reference engine and gives the bits of its linear model."""
    (tmp_path / "craft").mkdir()
    store = CountingStore(tmp_path / "kept")
    sims = {}
    for engine in ("reference", "warp"):
        craft, solve, made = coarse_s(tmp_path / "craft", engine)  # pyright: ignore[reportArgumentType]
        sims[engine] = hs.build(craft, made, solve, store=store)
    pins, ties = boat_trim(sims["warp"].craft)
    trims: dict[str, Trim] = {}
    for index, engine in enumerate(("reference", "warp", "reference", "warp")):
        problem, counting = counted(sims[engine], ties)
        start = time.perf_counter()
        trim = problem.solve(pins)
        print(f"{engine}: {counting.steps} steps, {time.perf_counter() - start:.2f} s")
        assert (counting.steps > 0) == (index < 2), (index, engine)
        assert trim.made_by["engine"] == ENGINES[engine]
        if engine in trims:
            assert_same_trim(trim, trims[engine])
            assert_same_state(trim, trims[engine])
        trims.setdefault(engine, trim)
    assert store.counts[TRIM_KIND] == 2
    first = _first_digests(sims["reference"], trims["reference"])
    second = _second_process(tmp_path, "reference", "coarse")
    assert second["steps"] == 0 and second["puts"].get(TRIM_KIND, 0) == 0
    assert second["model_steps"] > 0                   # a model made from the trim read back
    assert second["digests"] == first
