"""The trim problem and stage 1 of the trim, on the straight wake (design 19.32).

All tests use the engine `"reference"` (fp64, no GPU): the rank check of two flap commands needs
the exact symmetry of fp64. A captive solve of the reference boat costs about 1 s here, and a
stage 1 needs 5 solves for each iteration. The simulator is shared between the tests.
"""

import dataclasses
import json
import math
import re
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np
import pytest
from trim_craft import TEST_FAULT, Fault, propelled_boat_craft

import hydrosandbox as hs
from hydrosandbox.health import HealthLine, Kind, grouped
from hydrosandbox.sim import trim
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.trim import (
    ROLE_NO_EFFECT,
    ROLE_PINNED,
    ROLE_SOLVED,
    TrimProblem,
    context_of,
    settle,
    stage_1,
)

SPEED_MS = 6.0
FRONT_PITCH_DEG = 1.158
FRONT_RAKE_DEG = -0.579
BAND_DEG = 0.01
# Measured with the buoyancy of the reference boat (17.83 N up, -5.00 N m): see the task report.
BUOYANT_PITCH_DEG = 1.0664
BUOYANT_RAKE_DEG = -0.6307


@pytest.fixture(scope="module")
def boat() -> tuple[hs.Simulator, hs.Craft]:
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=SPEED_MS, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    return sim, vessel


def _commands(vessel: Any) -> dict[str, hs.Control]:
    return {
        "port": vessel.thing("flap_port", hs.Flap).command,
        "stbd": vessel.thing("flap_stbd", hs.Flap).command,
        "rake": vessel.thing("rake", hs.Joint).command,
        "yaw": vessel.thing("yaw", hs.Joint).command,
        "motor": vessel.part("prop", hs.Propeller).command,
    }


def _pins(vessel: Any, **more: float) -> dict[hs.Handle, float]:
    c = _commands(vessel)
    pins: dict[hs.Handle, float] = {
        hs.flight.speed: SPEED_MS,
        c["port"]: 0.0,
        c["stbd"]: 0.0,
        c["yaw"]: 0.0,
    }
    return pins


def _flow(problem: TrimProblem, values: Mapping[hs.Handle, float]) -> np.ndarray:
    return problem.captive_wrench(values)


def _solved(problem: TrimProblem, values: Mapping[hs.Handle, float]) -> np.ndarray:
    full = problem.residual(_flow(problem, values), values)
    return full[[2, 4]]


@pytest.fixture(scope="module")
def stage(boat: Any) -> trim.Stage1:
    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    return stage_1(problem, _pins(vessel), {})


def test_stage_1_rows_are_in_the_tolerance(boat: Any, stage: trim.Stage1, monkeypatch: Any) -> None:
    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    rake = _commands(vessel)["rake"]
    # (b) With the buoyancy as built.
    assert set(stage.free) == {hs.flight.pitch, rake}
    rows = _solved(problem, stage.values)
    assert np.all(np.abs(rows) <= problem.tolerance[[2, 4]])
    pitch, rake_cmd = math.degrees(stage.values[hs.flight.pitch]), math.degrees(stage.values[rake])
    print(
        f"buoyancy: pitch {pitch:.4f} deg, rake {rake_cmd:.4f} deg, iterations {stage.iterations}"
    )
    assert pitch == pytest.approx(BUOYANT_PITCH_DEG, abs=BAND_DEG)
    assert rake_cmd == pytest.approx(BUOYANT_RAKE_DEG, abs=BAND_DEG)
    # (a) With no buoyancy: the values of the probe of design 19.32 (the weight only).
    monkeypatch.setattr(trim, "volumes", lambda *args: ())
    bare = stage_1(problem, _pins(vessel), {})
    assert np.all(np.abs(_solved(problem, bare.values)) <= problem.tolerance[[2, 4]])
    pitch, rake_cmd = math.degrees(bare.values[hs.flight.pitch]), math.degrees(bare.values[rake])
    print(f"no buoyancy: pitch {pitch:.4f} deg, rake {rake_cmd:.4f} deg")
    assert pitch == pytest.approx(FRONT_PITCH_DEG, abs=BAND_DEG)
    assert rake_cmd == pytest.approx(FRONT_RAKE_DEG, abs=BAND_DEG)


def test_the_level_path(boat: Any) -> None:
    sim, vessel = boat
    c = _commands(vessel)
    pitch = 0.05
    problem = sim.trim_problem(motion=hs.STRAIGHT, ties={c["stbd"]: c["port"]})
    base = {hs.flight.pitch: pitch, c["port"]: 0.02, c["rake"]: -0.01, c["yaw"]: 0.03}
    nu, angles, speeds = problem.point({**base, hs.flight.speed: SPEED_MS})
    np.testing.assert_allclose(
        nu, [SPEED_MS * math.cos(pitch), 0, SPEED_MS * math.sin(pitch), 0, 0, 0]
    )
    motor = vessel.part("prop", hs.Propeller)
    assert speeds == {motor.speed: 0.0}  # not pinned, not a candidate: 0
    _, _, pinned = problem.point({**base, hs.flight.speed: SPEED_MS, c["motor"]: 40.0})
    assert pinned == {motor.speed: 40.0}
    assert angles[vessel.thing("flap_port", hs.Flap).angle] == 0.02
    assert angles[vessel.thing("flap_stbd", hs.Flap).angle] == 0.02  # the tie
    assert angles[vessel.thing("rake", hs.Joint).angle] == -0.01 and angles[vessel.thing("yaw", hs.Joint).angle] == 0.03
    nu, _, _ = problem.point({**base, hs.flight.surge: 5.5})
    np.testing.assert_allclose(nu, [5.5, 0, 5.5 * math.tan(pitch), 0, 0, 0])
    with pytest.raises(hs.MissingKeys, match="yaw_cmd"):
        problem.point(
            {hs.flight.pitch: pitch, hs.flight.speed: SPEED_MS, c["port"]: 0.0, c["rake"]: 0.0}
        )


def test_the_count_rule_and_the_rank_check(boat: Any) -> None:
    sim, vessel = boat
    c = _commands(vessel)
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    with pytest.raises(hs.UnknownKeys) as height:
        stage_1(problem, {**_pins(vessel), c["rake"]: 0.0}, {hs.flight.height: 1.0})
    assert height.value.data["guess"] == [str(hs.flight.height)]
    # Two flap commands that act the same way on the two rows.
    pins = {hs.flight.speed: SPEED_MS, hs.flight.pitch: 0.02, c["rake"]: 0.0, c["yaw"]: 0.0}
    with pytest.raises(hs.RankDeficient) as rank:
        stage_1(problem, pins, {})
    for name in ("flap_port_cmd", "flap_stbd_cmd"):
        assert name in str(rank.value) and name in str(rank.value.data["undetermined"])
    # One unknown too many.
    with pytest.raises(hs.IllPosedTrim) as many:
        stage_1(problem, {hs.flight.speed: SPEED_MS, c["yaw"]: 0.0}, {})
    for name in ("pitch", "rake_cmd", "flap_port_cmd", "force_z", "moment_y"):
        assert name in str(many.value)
    # One unknown too few.
    with pytest.raises(hs.IllPosedTrim, match="force_z"):
        stage_1(problem, {**_pins(vessel), c["rake"]: 0.0, hs.flight.pitch: 0.0}, {})
    # A free surge needs a guess.
    with pytest.raises(hs.IllPosedTrim, match="surge"):
        stage_1(problem, {c["port"]: 0.0, c["stbd"]: 0.0, c["yaw"]: 0.0, c["rake"]: 0.0}, {})


def _wrong_keys(vessel: Any) -> list[tuple[str, Callable[[TrimProblem], Any], str, type]]:
    c = _commands(vessel)
    base = _pins(vessel)
    other = hs.Control("other_cmd", "rad")
    alien = hs.Signal("other", "angle", "rad")
    return [
        (
            "pin on roll",
            lambda p: stage_1(p, {**base, hs.flight.roll: 0.0}, {}),
            "roll",
            hs.UnknownKeys,
        ),
        (
            "pin on an angle signal",
            lambda p: stage_1(p, {**base, vessel.thing("rake", hs.Joint).angle: 0.0}, {}),
            "rake.angle",
            hs.UnknownKeys,
        ),
        (
            "pin on another vessel",
            lambda p: stage_1(p, {**base, other: 0.0}, {}),
            "other_cmd",
            hs.UnknownKeys,
        ),
        (
            "pin on another signal",
            lambda p: stage_1(p, {**base, alien: 0.0}, {}),
            "other.angle",
            hs.UnknownKeys,
        ),
        (
            "pin on a row",
            lambda p: stage_1(p, {**base, hs.rows.force_z: 0.0}, {}),
            "force_z",
            hs.UnknownKeys,
        ),
        (
            "guess on roll",
            lambda p: stage_1(p, base, {hs.flight.roll: 0.0}),
            "roll",
            hs.UnknownKeys,
        ),
        (
            "guess on another vessel",
            lambda p: stage_1(p, base, {other: 0.0}),
            "other_cmd",
            hs.UnknownKeys,
        ),
        (
            "guess on height",
            lambda p: stage_1(p, base, {hs.flight.height: 0.0}),
            "height",
            hs.UnknownKeys,
        ),
        (
            "guess on a pin",
            lambda p: stage_1(p, base, {c["port"]: 0.0}),
            "flap_port_cmd",
            hs.IllPosedTrim,
        ),
        (
            "guess on surge with speed",
            lambda p: stage_1(p, base, {hs.flight.surge: 6.0}),
            "surge",
            hs.IllPosedTrim,
        ),
        (
            "pins on speed and surge",
            lambda p: stage_1(p, {**base, hs.flight.surge: 6.0}, {}),
            "surge",
            hs.IllPosedTrim,
        ),
        (
            "pin on a tied command",
            lambda p: stage_1(p, {**base, c["stbd"]: 0.0}, {}),
            "flap_stbd_cmd",
            hs.IllPosedTrim,
        ),
        (
            "guess on a tied command",
            lambda p: stage_1(
                p, {hs.flight.speed: 6.0, c["yaw"]: 0.0, c["rake"]: 0.0}, {c["stbd"]: 0.0}
            ),
            "flap_stbd_cmd",
            hs.IllPosedTrim,
        ),
        (
            "a non number",
            lambda p: stage_1(p, {**base, c["rake"]: float("nan")}, {}),
            "rake_cmd",
            hs.IllPosedTrim,
        ),
    ]


def test_each_wrong_key_is_named(boat: Any) -> None:
    sim, vessel = boat
    c = _commands(vessel)
    # The ties carry the tied command `flap_stbd_cmd` for the last cases.
    tied = sim.trim_problem(motion=hs.STRAIGHT, ties={c["stbd"]: c["port"]})
    plain = sim.trim_problem(motion=hs.STRAIGHT)
    for label, call, text, kind in _wrong_keys(vessel):
        problem = tied if label in ("pin on a tied command", "guess on a tied command") else plain
        with pytest.raises(kind) as error:
            call(problem)
        if label == "guess on height":  # the generic text names "height" too: read the data
            assert error.value.data["guess"] == [str(hs.flight.height)]
            continue
        assert text in str(error.value), label
    other = hs.Control("other_cmd", "rad")
    for label, ties, text, kind in [
        ("tie of another vessel", {other: c["port"]}, "other_cmd", hs.UnknownKeys),
        ("tie to another vessel", {c["port"]: other}, "other_cmd", hs.UnknownKeys),
        ("tie of a flight quantity", {hs.flight.roll: c["port"]}, "roll", hs.UnknownKeys),
        ("tie of a shaft command", {c["motor"]: c["port"]}, "prop_cmd", hs.UnknownKeys),
        ("tie to itself", {c["port"]: c["port"]}, "flap_port_cmd", hs.IllPosedTrim),
        (
            "a chain of ties",
            {c["stbd"]: c["port"], c["port"]: c["rake"]},
            "flap_port_cmd",
            hs.IllPosedTrim,
        ),
    ]:
        with pytest.raises(kind) as error:
            sim.trim_problem(motion=hs.STRAIGHT, ties=ties)
        assert text in str(error.value), label
    with pytest.raises(hs.UnknownKeys, match="sideways"):
        sim.trim_problem(motion=trim.Motion("sideways"))


def test_a_speed_too_low_fails_with_its_data(boat: Any, monkeypatch: Any) -> None:
    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    calls = []
    real = engine.captive

    def counted(nu: Any, angles: Any, *, pose: Any) -> Any:
        calls.append(1)
        return real(nu, angles, pose=pose)

    monkeypatch.setattr(engine, "captive", counted)
    pins = {**_pins(vessel), hs.flight.speed: 0.5}
    with pytest.raises(hs.TrimFailed) as error:
        stage_1(problem, pins, {})
    data = error.value.data
    assert {"values", "rows", "history"} <= set(data)
    assert "pitch" in data["values"] and "force_z" in data["rows"]  # type: ignore[operator]
    assert len(data["history"]) >= 1  # type: ignore[arg-type]
    assert 0 < len(calls) <= 8 * (1 + 2 * 2)
    assert error.value.document()["kind"] == "TrimFailed"


def test_height_and_shaft_pins_have_no_effect(boat: Any, stage: trim.Stage1) -> None:
    sim, vessel = boat
    c = _commands(vessel)
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    more = {**_pins(vessel), hs.flight.height: 0.4, c["motor"]: 40.0}
    again = stage_1(problem, more, {})
    assert again.values[hs.flight.pitch] == stage.values[hs.flight.pitch]
    assert again.values[c["rake"]] == stage.values[c["rake"]]
    assert again.values[hs.flight.height] == 0.4 and again.values[c["motor"]] == 40.0
    assert again.roles[hs.flight.height] == ROLE_NO_EFFECT == "no effect"
    assert again.roles[c["motor"]] == ROLE_NO_EFFECT
    assert again.roles[c["port"]] == ROLE_PINNED
    assert again.roles[hs.flight.pitch] == ROLE_SOLVED
    assert stage.free == again.free


@pytest.fixture(scope="module")
def propelled() -> tuple[hs.Simulator, hs.Craft]:
    """The propelled boat (`tests/trim_craft.py`) with no viscous record."""
    craft = propelled_boat_craft(viscous=False, engine="reference")
    return craft.sim, craft.craft


def test_a_shaft_pin_and_a_shaft_tie_on_the_propelled_boat(propelled: Any) -> None:
    """With an open-water record the shaft command is an unknown: a pin on it has the role
    "pinned" and frees one other unknown; `point` needs its value and gives it as the shaft
    speed. A tie of the shaft to a servo command is refused (shaft to shaft only)."""
    sim, vessel = propelled
    c = _commands(vessel)
    motor = vessel.part("prop", hs.Propeller)
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    assert problem.candidates[-1] == c["motor"]
    pins: dict[hs.Handle, float] = {c["port"]: 0.0, c["stbd"]: 0.0, c["yaw"]: 0.0, c["motor"]: 40.0}
    free = problem.unknowns(pins, {hs.flight.surge: 5.5})
    assert free == (hs.flight.pitch, hs.flight.surge, c["rake"])
    roles = trim._roles(problem, pins, free)  # pyright: ignore[reportPrivateUsage]
    assert roles[c["motor"]] == ROLE_PINNED
    base = {hs.flight.pitch: 0.02, hs.flight.speed: SPEED_MS, c["port"]: 0.0, c["stbd"]: 0.0,
            c["rake"]: 0.0, c["yaw"]: 0.0}
    with pytest.raises(hs.MissingKeys, match="prop_cmd"):
        problem.point(base)
    _, _, speeds = problem.point({**base, c["motor"]: 55.0})
    assert speeds == {motor.speed: 55.0}
    with pytest.raises(hs.IllPosedTrim, match="prop_cmd"):
        sim.trim_problem(motion=hs.STRAIGHT, ties={c["motor"]: c["rake"]})


def test_the_rank_data_of_stage_1(stage: trim.Stage1) -> None:
    print("jacobian", stage.jacobian[[2, 4]], "conditioning", stage.conditioning, stage.weakest)
    assert stage.jacobian.shape == (6, 2)
    assert 0.0 < stage.conditioning <= 1.0
    assert stage.weakest in stage.free
    assert stage.iterations >= 1


def test_a_captive_health_line_reaches_the_result(boat: Any) -> None:
    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    context = context_of(problem)
    assert context.craft is vessel

    def with_line(nu: Any, angles: Any, pose: Any) -> Any:
        wrench, drag, health = context.captive(nu, angles, pose)
        return wrench, drag, (*health, Kind("a_test_line").line("test line"))

    wrapped = trim.TrimProblem(dataclasses.replace(context, captive=with_line), hs.STRAIGHT, None)
    result = stage_1(wrapped, _pins(vessel), {})
    assert [line.text for line in result.health_lines
            if line.kind == Kind("a_test_line")] == ["test line"]
    assert stage_1(problem, _pins(vessel), {}).health_lines == ()


class _Steps:
    """An engine seam with no flow: each step gives the wrench `part_wrench` (parts, 6) and the
    lines of `lines_of(count)` (`count` from 0); `None` in place of the wrench at the step
    `fault_at` (a fault). With `grow`, the wrench of a step is `part_wrench` times `count + 1`
    (a march that does not settle). It counts its steps."""

    def __init__(self, part_wrench: np.ndarray, lines_of: Callable[[int], tuple[HealthLine, ...]],
                 fault_at: int | None = None, grow: bool = False) -> None:
        self._wrench, self._lines_of, self._fault_at = part_wrench, lines_of, fault_at
        self._grow = grow
        self.steps = 0

    def new_state(self) -> None:
        return None

    def step(self, state: Any, nu: Any, angles: Any, water: Any) -> EngineStep:
        count, self.steps = self.steps, self.steps + 1
        wrench = (None if count == self._fault_at
                  else self._wrench * (count + 1) if self._grow else self._wrench)
        return EngineStep(wrench, None, self._lines_of(count), None)


def test_a_residual_line_at_each_step_of_a_trim_march_gives_one_line(
    boat: Any, stage: trim.Stage1, monkeypatch: Any
) -> None:
    # Change 9 of design 19.46 (question 23): a trim gives one line for each condition, the
    # worst by its number, with no step words. The engine fake gives the flow wrench of the
    # captive solve at the point of stage 1 (the march settles at once, no correction) and a
    # residual line at each step with the numbers 1, 3, 2, 1, 3, 2, ... (three texts).
    from hydrosandbox.solver.device.step import RESIDUAL_LINE, SOLVE_RESIDUAL_KIND

    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    flow, _ = problem.captive_solve(stage.values)

    def residual(count: int) -> tuple[HealthLine, ...]:
        number = (1.0, 3.0, 2.0)[count % 3]
        return (SOLVE_RESIDUAL_KIND.line(RESIDUAL_LINE.format(value=number), number=number),)

    engine = _Steps(flow[np.newaxis, :], residual)
    fake = TrimProblem(dataclasses.replace(context_of(problem), engine=engine), hs.STRAIGHT, None)
    monkeypatch.setattr(trim, "stage_1", lambda *args: stage)
    made = fake.solve(_pins(vessel))
    assert made.corrections == 0 and made.steps == engine.steps >= 3
    assert [line.text for line in made.health_lines if line.kind == SOLVE_RESIDUAL_KIND] == [
        RESIDUAL_LINE.format(value=3.0)]
    # Ruling H17: the trim keeps one record for each condition, the worst line.
    (line,) = [line for line in made.health_lines if line.kind == SOLVE_RESIDUAL_KIND]
    assert line.number == 3.0 and line.step is None
    assert made.health_lines == tuple(group.line for group in grouped(made.health_lines))


def test_trim_failed_counts_its_step_from_0(boat: Any, stage: trim.Stage1) -> None:
    # Change 12 of design 19.46: `TrimFailed` of `settle` gives the step of the fault from 0, in
    # its text and in `data["step"]`; `data["steps"]` of a march that does not settle stays a
    # count. The seam `Fault` gives a fault at its first or its third step.
    sim, _ = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    context = context_of(problem)
    nu, angles, _ = problem.point(stage.values)
    for at, step in ((1, 0), (3, 2)):
        broken = TrimProblem(dataclasses.replace(context, engine=Fault(context.engine, at)),
                             hs.STRAIGHT, None)
        with pytest.raises(hs.TrimFailed, match=rf"at step {step} of this march") as error:
            settle(broken, context.engine.new_state(), nu, angles)
        assert error.value.data["step"] == step
        assert error.value.data["health"] == ["the engine had a fault: a test line"]
        records = [HealthLine.from_document(document)
                   for document in error.value.data["health_lines"]]  # type: ignore[union-attr]
        assert [line.text for line in records if line.kind == TEST_FAULT] == [
            "the engine had a fault: a test line"]
        # Ruling H17: one record for each condition of the march.
        assert len(records) == len(grouped(records))


def test_the_error_data_of_a_failed_trim_is_strict_json(boat: Any, stage: trim.Stage1) -> None:
    # Change 14 of design 19.46: `data["health"]` holds the texts and `data["health_lines"]` the
    # documents of the records. A number that is infinite is the text "inf" in a document (ruling
    # H15), and a `nan` number is None, so the document of the error is strict JSON.
    sim, _ = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    nu, angles, _ = problem.point(stage.values)
    infinite = Kind("a_test_line").line("an infinite number", number=math.inf)
    no_number = Kind("a_test_other_line").line("a nan number", number=math.nan)
    fault = TEST_FAULT.line("the engine had a fault: a test line")
    engine = _Steps(np.zeros((1, 6)), lambda count: (fault, infinite, no_number), fault_at=0)
    broken = TrimProblem(dataclasses.replace(context_of(problem), engine=engine), hs.STRAIGHT,
                         None)
    with pytest.raises(hs.TrimFailed) as error:
        settle(broken, None, nu, angles)
    document = error.value.document()
    assert json.loads(json.dumps(document, allow_nan=False)) == document
    data = document["data"]
    assert isinstance(data, dict)
    assert data["health"] == [fault.text, infinite.text, no_number.text]
    # The order of the records is not a contract (question 24, ruling H16): by kind.
    documents = data["health_lines"]
    assert isinstance(documents, list)
    by_kind = {document["kind"]: document for document in documents}
    assert len(by_kind) == len(documents) == 3
    assert by_kind == {line.kind.name: line.document() for line in (fault, infinite, no_number)}
    assert {name: document["number"] for name, document in by_kind.items()} == {
        TEST_FAULT.name: None, "a_test_line": "inf", "a_test_other_line": None}


def test_the_error_data_of_a_march_that_does_not_settle_holds_its_records(
    boat: Any, stage: trim.Stage1
) -> None:
    # Change 14 of design 19.46 and ruling H17: the `TrimFailed` of a march that is not settled
    # holds the texts in `data["health"]` and, in `data["health_lines"]`, the document of the
    # worst line of each condition. The fake engine gives a wrench that grows at each step and
    # a residual line with the number of the step.
    from hydrosandbox.solver.device.step import RESIDUAL_LINE, SOLVE_RESIDUAL_KIND

    sim, _ = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    nu, angles, _ = problem.point(stage.values)

    def residual(count: int) -> tuple[HealthLine, ...]:
        return (SOLVE_RESIDUAL_KIND.line(RESIDUAL_LINE.format(value=float(count)),
                                         number=float(count)),)

    engine = _Steps(np.ones((1, 6)), residual, grow=True)
    broken = TrimProblem(dataclasses.replace(context_of(problem), engine=engine), hs.STRAIGHT,
                         None)
    with pytest.raises(hs.TrimFailed, match="is not settled") as error:
        settle(broken, None, nu, angles)
    data = error.value.data
    worst = float(engine.steps - 1)
    assert data["steps"] == engine.steps
    assert data["health"] == [RESIDUAL_LINE.format(value=worst)]
    (record,) = [HealthLine.from_document(document)
                 for document in data["health_lines"]]  # type: ignore[union-attr]
    assert record.kind == SOLVE_RESIDUAL_KIND and record.number == worst


def test_a_pin_in_degrees_is_refused_at_once(boat: Any) -> None:
    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    pins = {**_pins(vessel), _commands(vessel)["yaw"]: 20.0}
    with pytest.raises(hs.LooksLikeDegrees, match="yaw") as error:
        stage_1(problem, pins, {})
    assert error.value.data["keys"] == [str(vessel.thing("yaw", hs.Joint).angle)]


def test_a_newton_step_that_looks_like_degrees_fails_the_trim(boat: Any) -> None:
    sim, vessel = boat
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    pins = {**_pins(vessel), hs.flight.speed: 0.5}
    with pytest.raises(hs.TrimFailed) as error:
        stage_1(problem, pins, {})
    # Final fix wave, item 12: an iterate of the solver is not an input in degrees.
    reason = str(error.value.data["reason"])
    assert reason.startswith("the trim diverged: the iterate has ")
    assert "looks like degrees" not in reason and "give radians" not in reason
    assert re.search(r"=-?\d[\d.e+-]* rad", reason), reason


def test_a_trim_problem_refuses_a_sea(boat: Any) -> None:
    sim, _ = boat
    sea = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
    with pytest.raises(hs.InvalidDefinition, match="steady solve"):
        sim.trim_problem(motion=hs.STRAIGHT, sea=sea)
    plain = sim.trim_problem(motion=hs.STRAIGHT)
    none = sim.trim_problem(motion=hs.STRAIGHT, sea=None)
    assert np.array_equal(none.tolerance, plain.tolerance)
