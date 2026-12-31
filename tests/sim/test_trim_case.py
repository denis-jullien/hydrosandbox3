"""The trim case, the ids of a trim and the platform (stage 4, Task 3; rulings Y2, Y6, Y17).

- `hs.TrimCase`: the trim problem as a plain, frozen record; its checks, its document (each float
  at full precision, so each value moves a key) and its label.
- The `made_by` of a trim, a state, a command and a result: the ids that each reads, no id of
  the simulator. A simulator with another time constant takes a trim; a state and a command
  hold the actuation id too.
- Each field of `hs.Solve` moves an id of the solve, so the three ids hold the whole solve.
- `platform_of`: the numpy version, or the GPU, the driver and the Warp version.

The tests with a simulator use the GPU (Warp); the reference boat of `tests/trim_craft.py`.
"""

import copy as copy_module
import dataclasses
import json
import pickle
import subprocess
from collections.abc import Iterator
from typing import Any, cast

import numpy as np
import pytest
from k0 import remade, with_actuator
from trim_craft import Solved, TrimSetup, boat_solve

import hydrosandbox as hs
from hydrosandbox.sim.engines import platform_of
from hydrosandbox.sim.simulator import RESULT_IDS, STATE_IDS, TRIM_IDS
from hydrosandbox.sim.trim import context_of, problem_of
from hydrosandbox.solver.device import runtime
from hydrosandbox.store import key_of
from tests.baseline import adapter
from tests.baseline.crafts import MINIPOC_TRIM, TRIMS, saved_minipoc

SPEED = hs.flight.speed
PORT = hs.Control("flap_port_cmd", "rad")
STBD = hs.Control("flap_stbd_cmd", "rad")
PITCH = hs.flight.pitch


# 1. The record (no GPU)


def test_a_case_refuses_a_wrong_key_a_wrong_value_and_a_wrong_tie() -> None:
    for pins in ({hs.Signal("rake", "angle"): 0.0}, {"speed": 6.0}, [(SPEED, 6.0)]):
        with pytest.raises(hs.InvalidDefinition, match="trim case"):
            hs.TrimCase(pins)  # type: ignore[arg-type]
    for value in (True, np.bool_(False), "6.0", None, 1j):
        with pytest.raises(hs.InvalidDefinition, match="real number") as error:
            hs.TrimCase({SPEED: value})  # type: ignore[dict-item]
        assert error.value.data["key"] == "speed"
        with pytest.raises(hs.InvalidDefinition, match="guess on pitch"):
            hs.TrimCase({SPEED: 6.0}, guess={PITCH: value})  # type: ignore[dict-item]
    for ties in ({PITCH: PORT}, {STBD: PITCH}, {STBD: "flap_port_cmd"}, [(STBD, PORT)]):
        with pytest.raises(hs.InvalidDefinition, match="ties|tie "):
            hs.TrimCase({SPEED: 6.0}, ties=ties)  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="motion"):
        hs.TrimCase({SPEED: 6.0}, motion="straight")  # type: ignore[arg-type]
    # The record checks the types only: a value that is not finite is for the solve to refuse.
    assert hs.TrimCase({SPEED: float("nan")}).pins[SPEED] != 0.0


def test_a_case_holds_floats_in_the_given_order_and_compares_as_maps() -> None:
    case = hs.TrimCase({SPEED: 6, PORT: np.float64(0.0)}, ties={STBD: PORT}, guess=None)
    assert list(case.pins) == [SPEED, PORT]
    assert all(type(value) is float for value in case.pins.values())
    assert case.motion is hs.STRAIGHT and dict(case.guess) == {}
    other = hs.TrimCase({PORT: 0.0, SPEED: 6.0}, motion=hs.STRAIGHT, ties={STBD: PORT}, guess={})
    assert case == other and case.document() == other.document() and case.label == other.label
    assert case != hs.TrimCase({SPEED: 6.0, PORT: 0.0})
    with pytest.raises(dataclasses.FrozenInstanceError):
        case.pins = {}  # type: ignore[misc]
    with pytest.raises(TypeError):
        case.pins[SPEED] = 7.0  # type: ignore[index]


def test_a_case_goes_through_replace_deepcopy_and_pickle() -> None:
    """Review m1 of Task 3: the three copies give an equal case with read-only maps."""
    case = hs.TrimCase({SPEED: 6.0, PORT: 0.0}, ties={STBD: PORT}, guess={PITCH: 0.01})
    moved = dataclasses.replace(case, guess={PITCH: 0.02})
    assert moved != case and moved.guess[PITCH] == 0.02 and moved.pins == case.pins
    assert dataclasses.replace(case) == case
    for copy in (copy_module.deepcopy(case), pickle.loads(pickle.dumps(case))):
        assert copy == case and copy is not case
        assert copy.document() == case.document() and copy.declared_at == case.declared_at
        assert list(copy.pins) == list(case.pins)
        with pytest.raises(TypeError):
            copy.pins[SPEED] = 7.0  # type: ignore[index]
        with pytest.raises(TypeError):
            copy.ties[STBD] = STBD  # type: ignore[index]


def test_the_document_is_json_with_kinds_and_full_precision() -> None:
    case = hs.TrimCase({SPEED: 6.0, PORT: 0.0}, ties={STBD: PORT}, guess={PITCH: 0.01})
    document = case.document()
    assert json.loads(json.dumps(document)) == document
    assert document == {
        "type": "TrimCase", "motion": "straight",
        "pins": {"quantity:speed": 6.0, "control:flap_port_cmd": 0.0},
        "ties": {"control:flap_stbd_cmd": "control:flap_port_cmd"},
        "guess": {"quantity:pitch": 0.01},
    }
    # A pin below the 9th digit, a guess, a tie and an int against a float.
    near = hs.TrimCase({SPEED: 6.0 + 1e-12, PORT: 0.0}, ties={STBD: PORT}, guess={PITCH: 0.01})
    assert near.label == case.label                    # 9 digits for a person
    keys = {key_of(c.document()) for c in (
        case, near,
        hs.TrimCase({SPEED: 6.0, PORT: 0.0}, ties={STBD: PORT}, guess={PITCH: 0.02}),
        hs.TrimCase({SPEED: 6.0, PORT: 0.0}, ties={STBD: PORT}),
        hs.TrimCase({SPEED: 6.0, PORT: 0.0}, guess={PITCH: 0.01}),
    )}
    assert len(keys) == 5
    assert key_of(hs.TrimCase({SPEED: 6}).document()) == key_of(
        hs.TrimCase({SPEED: 6.0}).document())


def test_the_label_names_the_motion_each_pin_and_each_tie() -> None:
    craft, _ = saved_minipoc()
    case = adapter.trim_case(craft, MINIPOC_TRIM)
    assert isinstance(case, hs.TrimCase) and not isinstance(case, adapter.TrimCase)
    label = case.label
    print(label)
    assert label.startswith("straight: speed=6, ")
    for name in ("flap_port", "yaw_port"):
        assert f"{adapter.command_of(craft, name).name}=0" in label
    for a, b in MINIPOC_TRIM.ties.items():
        assert f"{adapter.command_of(craft, a).name}={adapter.command_of(craft, b).name}" in label
    assert "guess" not in label
    assert hs.TrimCase({SPEED: 6.123456789123}, guess={PITCH: 0.01}).label == (
        "straight: speed=6.12345679; guess pitch=0.01")


# 2. The fields of hs.Solve (no GPU)


def test_each_field_of_the_solve_moves_an_id_of_the_solve() -> None:
    """Ruling Y2: a trim holds the three ids of the solve, not the document of the simulator. So
    each field of `hs.Solve` but `declared_at` must move one of them (checked at c6dc007: none is
    missing). A new field fails here until it is in an id and in this list."""
    base = boat_solve("tripped")
    changed: dict[str, hs.Solve] = {
        "dt_s": base.with_(dt_s=0.004),
        "reference_speed_ms": base.with_(reference_speed_ms=7.0),
        "speed_range_ms": base.with_(speed_range_ms=(3.0, 10.0)),
        "parts": base.with_(parts={"front_foil": hs.PartMesh(4)}),
        "step_ratio_limits": base.with_(step_ratio_limits=(0.4, 2.0)),
        "te_fraction": base.with_(te_fraction=0.25),
        "wake_length_m": base.with_(wake_length_m=3.0),
        "wake_core": base.with_(wake_core=base.wake_core / 2.0),
        "free_wake_m": base.with_(free_wake_m=None),
        "wake_merge": base.with_(wake_merge=0.0),
        "density_kgm3": base.with_(density_kgm3=1000.0),
        "free_surface": base.with_(free_surface="image"),
        "wave_table": base.with_(wave_table="wave-table.npz"),
        "wave_min_speed_ms": base.with_(wave_min_speed_ms=3.0),
        "sea_surface": base.with_(sea_surface="calm"),
        "straight_wake_below_ms": base.with_(straight_wake_below_ms=1.0),
        "ventilation": base.with_(ventilation="on"),
        "tables": base.with_(tables=None),
        "transition": base.with_(transition="free"),
        "viscosity_m2s": base.with_(viscosity_m2s=1.0e-6),
        "lift": base.with_(lift="lattice"),
        "lift_passes": base.with_(lift_passes=3),
        "engine": base.with_(engine="reference"),
        "loft_tolerance": base.with_(loft_tolerance=base.loft_tolerance * 2.0),
        "solid_cuts": base.with_(solid_cuts="lattice"),
        "solid_tolerance": base.with_(solid_tolerance=base.solid_tolerance * 2.0),
        "_changes": base.with_part("front_foil", chordwise=4),
    }
    names = {f.name for f in dataclasses.fields(hs.Solve)} - {"declared_at"}
    assert set(changed) == names

    def ids(solve: hs.Solve) -> tuple[str, str, str]:
        return solve.mesh_id, solve.flow_id, solve.viscous_id

    for name, solve in changed.items():
        moved = [i for i, (a, b) in enumerate(zip(ids(solve), ids(base), strict=True)) if a != b]
        assert moved, f"the field {name} moves no id of the solve"


# 3. The platform


@pytest.fixture
def fresh_driver() -> Iterator[None]:
    """The driver is read again before and after the test (`runtime._driver` keeps it)."""
    runtime._driver.cache_clear()  # pyright: ignore[reportPrivateUsage]
    yield
    runtime._driver.cache_clear()  # pyright: ignore[reportPrivateUsage]


def test_the_platform_of_the_reference_is_the_numpy_version() -> None:
    assert platform_of("reference") == f"numpy {np.__version__}"
    with pytest.raises(hs.InvalidDefinition, match="no device"):
        platform_of("reference", "cuda:0")
    with pytest.raises(hs.UnknownKeys, match="numpy"):
        platform_of("numpy")


@pytest.mark.gpu
def test_the_platform_of_warp_is_the_gpu_the_driver_and_warp(
    fresh_driver: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import warp as wp

    driver = subprocess.run(
        ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader", "--id=0"],
        capture_output=True, text=True, check=True, timeout=10).stdout.strip()
    calls: list[object] = []
    run = subprocess.run

    def counted(*args: Any, **kwargs: Any) -> Any:
        if args and args[0][0] == "nvidia-smi":                 # Warp runs `uname` too
            calls.append(args)
        return run(*args, **kwargs)

    monkeypatch.setattr(runtime.subprocess, "run", counted)
    text = platform_of("warp", "cuda:0")
    print(text)
    assert text == f"{wp.get_device('cuda:0').name}, driver {driver}, Warp {wp.__version__}"
    assert platform_of("warp") == text and len(calls) == 1      # read one time in a process
    with pytest.raises(hs.NoDevice):
        platform_of("warp", "cpu")


@pytest.mark.gpu
def test_with_no_nvidia_smi_the_driver_is_unknown(
    fresh_driver: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    # Warp starts with the PATH of the process (it runs `uname` at its start); then the driver
    # is read again with no nvidia-smi on the path.
    runtime.start(None)
    runtime._driver.cache_clear()  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setenv("PATH", str(tmp_path))                   # no nvidia-smi on the path
    assert ", driver unknown, Warp " in platform_of("warp")


# 4. The ids of a trim, a state, a command and a result (GPU)


def _ids_of(sim: hs.Simulator) -> dict[str, str]:
    """The ids of a trim of `sim`, as its trim problem gives them."""
    return dict(context_of(sim.trim_problem(motion=hs.STRAIGHT)).made_by)


@pytest.mark.gpu
def test_the_case_of_a_solve_is_the_case_of_its_call(boat: TrimSetup) -> None:
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT, ties=boat.ties)
    guess: dict[hs.Handle, float] = {PITCH: 0.01}
    trim = problem.solve(boat.pins, guess=guess)
    assert trim.case == hs.TrimCase(boat.pins, motion=hs.STRAIGHT, ties=boat.ties, guess=guess)
    assert list(trim.case.pins) == list(boat.pins)
    # Review m2 of Task 3: a key of the wrong kind in `solve` (a signal, a text) gives
    # `UnknownKeys` with the known unknowns, as before stage 4; a bool value is refused by the
    # case (`InvalidDefinition`).
    angle = boat.craft.thing("rake", hs.Joint).angle
    wrong: list[tuple[Any, Any]] = [({**boat.pins, angle: 0.0}, None),
                                    ({**boat.pins, "rake_cmd": 0.0}, None), (boat.pins, {angle: 0.0})]
    for pins, given in wrong:
        with pytest.raises(hs.UnknownKeys, match="Known unknowns: pitch, surge"):
            problem.solve(pins, guess=given)
    with pytest.raises(hs.InvalidDefinition, match="real number"):
        problem.solve({**boat.pins, boat.rake: True})


@pytest.mark.gpu
def test_the_adapter_makes_a_trim_through_the_public_record(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    # The boat of `trim_craft` is in unbounded water ("none"): the case of the baseline with no
    # height pin.
    case = TRIMS["reference_boat"]._replace(height_m=None)
    assert boat_solved.trim.case == adapter.trim_case(boat.craft, case)


@pytest.mark.gpu
def test_each_object_holds_the_ids_that_it_reads(boat: TrimSetup, boat_solved: Solved) -> None:
    sim, trim = boat.sim, boat_solved.trim
    assert tuple(trim.made_by) == TRIM_IDS and "simulator" not in trim.made_by
    assert trim.made_by["platform"] == sim.platform == platform_of("warp")
    assert trim.made_by["code"] == hs.code_id() and trim.made_by["engine"] == "warp-fp32"
    actuation = {"actuation": boat.craft.ids.actuation}
    state, command = sim.state(trim), sim.command(trim)
    assert tuple(state.made_by) == tuple(command.made_by) == STATE_IDS
    assert state.made_by == command.made_by == {**trim.made_by, **actuation}
    result = sim.captive({hs.flight.surge: 6.0})
    assert tuple(result.made_by) == RESULT_IDS and result.made_by["platform"] == sim.platform
    assert {k: result.made_by[k] for k in TRIM_IDS} == dict(trim.made_by)


@pytest.mark.gpu
def test_another_time_constant_takes_the_trim_and_refuses_the_state_and_the_command(
    boat: TrimSetup, boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ruling Y2: simulator B of the craft with one time constant changed takes the trim of A;
    its `advance` refuses a state and a command of A and names `actuation`."""
    sim_a, trim_a = boat.sim, boat_solved.trim
    actuator = boat.craft.actuators[0]
    craft_b = with_actuator(boat.craft, actuator.name,
                            time_constant_s=actuator.time_constant_s * 2.0)
    assert craft_b.ids.actuation != boat.craft.ids.actuation
    sim_b = hs.build(craft_b, sim_a.mesh, sim_a.solve)
    assert sim_b.id != sim_a.id and _ids_of(sim_b) == dict(trim_a.made_by)
    # `linear_model` takes the trim: the check passes (the 9 s of `linearize` are not run), and
    # the trim is adopted one time (ruling Y19): the Jacobian and the model get one trim of B.
    # The bits of the real model: `test_kept_trim.py`.
    from hydrosandbox.sim import linear, linearize

    monkeypatch.setattr(linearize, "linearize", lambda trim, lines: ("jacobian", trim))
    monkeypatch.setattr(linear, "linear_model", lambda trim, jac: ("model", trim, jac))
    model = cast(tuple[Any, ...], sim_b.linear_model(trim_a))
    assert model[0] == "model" and model[2] == ("jacobian", model[1])
    assert model[1] is not trim_a and context_of(problem_of(model[1])).owner is sim_b
    monkeypatch.undo()
    command_b = sim_b.command(trim_a)
    assert command_b.made_by == {**trim_a.made_by, "actuation": craft_b.ids.actuation}
    assert sim_b.thrust_of(trim_a) == sim_a.thrust_of(trim_a)
    state_a, command_a = sim_a.state(trim_a), sim_a.command(trim_a)
    with pytest.raises(hs.InvalidDefinition, match="this state .*simulator.*actuation") as error:
        sim_b.advance(state_a, command_b)
    assert error.value.data["differ"] == ["actuation"]
    assert "sim.state(trim) takes the trim of a simulator with the same trim ids" in str(
        error.value)
    # Ruling Y19: `sim_b.state(trim_a)` adopts the trim, so it is a state of B (review m3 of
    # Task 3); a command of A is refused.
    state_b = sim_b.state(trim_a)
    assert state_b.made_by["actuation"] == craft_b.ids.actuation
    with pytest.raises(hs.InvalidDefinition, match="this command .*simulator.*actuation") as error:
        sim_b.advance(state_b, command_a)
    assert error.value.data["differ"] == ["actuation"]
    assert sim_b.advance(state_b, command_b, outside=sim_b.thrust_of(trim_a)).stepped


@pytest.mark.gpu
def test_another_mass_or_another_engine_refuses_the_trim(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    sim_a, trim_a = boat.sim, boat_solved.trim
    body = boat.craft.body
    craft_c = remade(boat.craft, body=hs.Body(body.mass_kg + 5.0, body.cg_m,
                                              inertia_cg_kgm2=body.inertia_cg_kgm2))
    sim_c = hs.build(craft_c, sim_a.mesh, sim_a.solve)
    for call in (sim_c.linear_model, sim_c.linearize, sim_c.command, sim_c.state,
                 sim_c.thrust_of):
        with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
            call(trim_a)
        assert error.value.data["differ"] == ["mass"]
        assert f"mass {trim_a.made_by['mass']} (this simulator: {craft_c.ids.mass})" in str(
            error.value)
    # A trim of the reference engine (its ids: a stand-in made with `dataclasses.replace`; a
    # trim of the boat takes 150 s on the reference engine) is refused on Warp, and a Warp trim
    # on the reference engine.
    sim_r = hs.build(boat.craft, sim_a.mesh, sim_a.solve.with_(engine="reference"))
    reference = _ids_of(sim_r)
    assert reference["platform"] == f"numpy {np.__version__}"
    stand_in = dataclasses.replace(trim_a, made_by=reference)
    with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
        sim_a.command(stand_in)
    assert error.value.data["differ"] == ["flow", "engine", "platform"]
    assert "engine reference-numpy (this simulator: warp-fp32)" in str(error.value)
    with pytest.raises(hs.InvalidDefinition, match="engine warp-fp32") as error:
        sim_r.command(trim_a)
    assert error.value.data["differ"] == ["flow", "engine", "platform"]
    # A trim of the code of before stage 4 holds a simulator id: refused, the name is said.
    old = dataclasses.replace(trim_a, made_by={**trim_a.made_by, "simulator": sim_a.id})
    with pytest.raises(hs.InvalidDefinition, match=r"simulator \S+ \(not an id of this simulator\)") as error:
        sim_a.command(old)
    assert error.value.data["extra"] == ["simulator"]
