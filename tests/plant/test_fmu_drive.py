"""The FMU drive (`hydrosandbox.plant.fmu_drive`; POC hydraulics design 5.3 and 5.4,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`) with the FMU of the POC hydraulics.

The expected values come from the README of the sheets and from the sheets
(`vessels/poc/hydraulics/README.md`, `models/*.hmf`), not from the module:

- The rod: flap 0.14 (sin 15 deg - sin flap), rake 0.98 (sin 4 deg + sin rake), yaw
  0.25 (sin 35 deg + sin yaw). Retract is + flap; extend is + rake. The README takes extend for
  the two yaws; which way the rods of the boat move is not known.
- A rod force is positive when it retracts the rod.
- In the three actuator sheets `pA` is the pressure at the valve port of the line to the port P1 of
  the cylinder (area `A_1`, the full bore) and `pB` that of the line to P2 (area `A_2`, the bore
  less the rod). So `pA` extends the rod and `pB` retracts it. At rest the lines carry no flow and
  the friction of the cylinder is viscous, thus zero: `pA A_1 = pB A_2 + force`.
"""

import functools
import math
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import DriveFault, DriveStep
from hydrosandbox.plant.drive import LoadLaw
from hydrosandbox.plant.fmu_drive import FmuDrive, InputFailure, RodLink
from hydrosandbox.solver.load_slopes import LoadSlopes

ROOT = Path(__file__).resolve().parents[2]
FMU = ROOT / "vessels/poc/hydraulics/poc_fmu.fmu"

FLAP = RodLink("flap_port", "flap_P", 0.14, math.radians(15.0), True)
RAKE = RodLink("rake_port", "rake_P", 0.98, math.radians(4.0), False)
YAW = RodLink("yaw_port", "yaw_P", 0.25, math.radians(35.0), False)
SIX = (
    FLAP, RodLink("flap_stbd", "flap_S", 0.14, math.radians(15.0), True),
    RAKE, RodLink("rake_stbd", "rake_S", 0.98, math.radians(4.0), False),
    YAW, RodLink("yaw_stbd", "yaw_S", 0.25, math.radians(35.0), False),
)
TRAVEL_DEG = {"flap_port": (-9.0, 15.0), "rake_port": (-4.0, 10.0), "yaw_port": (-35.0, 35.0)}
"""The travels of the sheets: `stroke` of the flap sheet, `lever` of the rake and the yaw sheet."""

TRIM_DEG = {"flap": 1.216, "rake": 0.434, "yaw": 0.0}
TRIM_NM = {"flap": -6239.0, "rake": -4310.0, "yaw": 0.0}
"""The angles and the loads of the POC at the trim of 25 kt (the spike, design 4); yaw load 0."""

BORE_ROD_M = {"flap": (0.074, 0.0254), "rake": (0.044, 0.019), "yaw": (0.044, 0.019)}
"""`bore` and `rod` of `flap_actuator.hmf`, `rake_actuator.hmf` and `yaw_actuator.hmf`."""


def _six(values: Mapping[str, float], scale: float = 1.0) -> dict[str, float]:
    return {link.thing: scale * values[link.thing.partition("_")[0]] for link in SIX}


TRIM = _six(TRIM_DEG, math.radians(1.0))
LOADS = _six(TRIM_NM)


def _drive(settle_s: float = 2.0) -> FmuDrive:
    return FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=settle_s)


def _started(settle_s: float = 2.0, loads: Mapping[str, float] = LOADS
             ) -> Iterator[tuple[FmuDrive, DriveStep]]:
    drive = _drive(settle_s)
    try:
        yield drive, drive.start(TRIM, loads)
    finally:
        drive.close()


@pytest.fixture
def started() -> Iterator[tuple[FmuDrive, DriveStep]]:
    yield from _started()


@pytest.fixture
def instances(monkeypatch) -> list[Any]:
    """The FMU instances that exist: `fmi2Instantiate` adds one, `fmi2FreeInstance` removes it."""
    from fmpy.fmi2 import FMU2Slave

    alive: list[Any] = []
    make, free = FMU2Slave.fmi2Instantiate, FMU2Slave.fmi2FreeInstance

    @functools.wraps(make)   # FMPy reads the types of the call from the signature
    def instantiate(self, *args):
        alive.append(make(self, *args))
        return alive[-1]

    @functools.wraps(free)
    def free_instance(self, c):
        alive.remove(c)
        free(self, c)

    monkeypatch.setattr(FMU2Slave, "fmi2Instantiate", instantiate)
    monkeypatch.setattr(FMU2Slave, "fmi2FreeInstance", free_instance)
    return alive


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    """The folder where the module makes its temporary folders."""
    path = tmp_path / "unpacked"
    path.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(path))
    return path


def _break_the_input(monkeypatch) -> None:
    """From now on the FMU gets NaN as the force of the port flap. The drive refuses an input that
    is not finite, so the test changes the input at the call of FMPy."""
    from fmpy.fmi2 import FMU2Slave

    real = FMU2Slave.setReal

    def set_real(self, references, values):
        inputs = len(values) == 5 * len(SIX)   # not the call for the one parameter
        real(self, references, [values[0], math.nan, *values[2:]] if inputs else values)

    monkeypatch.setattr(FMU2Slave, "setReal", set_real)


def _off_deg(step: DriveStep, references: Mapping[str, float]) -> dict[str, float]:
    return {n: math.degrees(step.angles[n] - references[n]) for n in references}


@pytest.mark.parametrize("link", [FLAP, RAKE, YAW], ids=lambda link: link.thing)
def test_rod_and_angle_are_inverse(link):
    low, high = TRAVEL_DEG[link.thing]
    for k in range(101):
        angle = math.radians(low + (high - low) * k / 100)
        assert link.angle_rad(link.rod_m(angle)) == pytest.approx(angle, abs=1e-12)


def test_the_rod_is_that_of_the_readme():
    assert FLAP.rod_m(math.radians(15.0)) == pytest.approx(0.0, abs=1e-15)
    assert RAKE.rod_m(math.radians(-4.0)) == pytest.approx(0.0, abs=1e-15)
    assert YAW.rod_m(math.radians(-35.0)) == pytest.approx(0.0, abs=1e-15)
    # The stroke of the flap sheet is 0.0582 m for +15 to -9 deg, and its `e0` is the rod at 0 deg.
    assert FLAP.rod_m(math.radians(-9.0)) == pytest.approx(0.0582, abs=1e-4)
    assert FLAP.rod_m(0.0) == pytest.approx(0.036234666314352904, abs=1e-15)
    # Extend is + rake and + yaw.
    assert RAKE.rod_m(math.radians(4.0)) == pytest.approx(2 * 0.98 * math.sin(math.radians(4.0)))
    assert YAW.rod_m(math.radians(35.0)) == pytest.approx(2 * 0.25 * math.sin(math.radians(35.0)))


@pytest.mark.parametrize("link", [FLAP, RAKE, YAW], ids=lambda link: link.thing)
def test_a_load_toward_plus_angle_pushes_the_rod_that_way(link):
    # The virtual work: `dx` is an extension and the force is positive when it retracts.
    da = 1e-6
    for angle_deg in (-3.0, 0.0, 5.0):
        for load in (-6239.0, 1000.0):
            angle = math.radians(angle_deg)
            dx = link.rod_m(angle + da / 2) - link.rod_m(angle - da / 2)
            assert link.force_n(angle, load) * dx == pytest.approx(-load * da, rel=1e-6)
    # A load toward + angle retracts the rod of a flap and extends that of a rake and a yaw.
    assert FLAP.force_n(0.0, 1000.0) == pytest.approx(1000.0 / 0.14)
    assert RAKE.force_n(0.0, 1000.0) == pytest.approx(-1000.0 / 0.98)
    assert YAW.force_n(0.0, 1000.0) == pytest.approx(-1000.0 / 0.25)


def test_a_rod_outside_the_lever_gives_nan():
    for link in (FLAP, RAKE, YAW):
        for rod in (-2.0, 2.0, math.nan):
            assert math.isnan(link.angle_rad(rod))


def test_the_drive_starts_at_its_reference(started):
    drive, step = started
    assert drive.things == tuple(link.thing for link in SIX)
    assert set(step.angles) == set(drive.things)
    assert max(map(abs, _off_deg(step, TRIM).values())) < 0.02


def test_the_first_step_moves_nothing(started):
    drive, step = started
    after = drive.step(TRIM, LOADS, 0.01)
    assert max(map(abs, _off_deg(after, step.angles).values())) < 0.02


def test_the_inputs_are_set_before_the_initialisation(monkeypatch):
    # README of the sheets: with inputs set after `fmi2EnterInitializationMode` the blocks with
    # memory start from a reference of zero. The angles do not show this fault: the speed limit of
    # the loop makes it small. So the test reads the inputs of the real FMU instance at the moment
    # of that call.
    import fmpy
    from fmpy.fmi2 import FMU2Slave

    value_of = {v.name: v.valueReference for v in fmpy.read_model_description(FMU).modelVariables}
    names = [f"{link.prefix}_{kind}_in" for link in SIX for kind in ("ref", "force")]
    seen: list[list[float]] = []
    real = FMU2Slave.enterInitializationMode

    def enter(self):
        seen.append(self.getReal([value_of[name] for name in names]))
        real(self)

    monkeypatch.setattr(FMU2Slave, "enterInitializationMode", enter)
    drive = _drive(settle_s=0.01)
    try:
        drive.start(TRIM, LOADS)
    finally:
        drive.close()
    expected = [value for link in SIX for value in (
        link.rod_m(TRIM[link.thing]), link.force_n(TRIM[link.thing], LOADS[link.thing]))]
    assert len(seen) == 1
    assert seen[0] == pytest.approx(expected, rel=1e-12)


def test_the_signals_are_the_other_outputs(started):
    _, step = started
    assert len(step.signals) == 41 - 6   # the outputs of modelDescription.xml, less the six rods
    assert not [n for n in step.signals if n.startswith("out_") or n.endswith("_x")]
    assert step.signals["p_junction"] == pytest.approx(250e5, rel=0.02)   # `p_set` of the sheets


def _left_force(step: DriveStep, prefix: str) -> float:
    """`pA A_1 - pB A_2` in N: the force of the oil on the rod, positive when it extends it."""
    bore, rod = BORE_ROD_M[prefix.partition("_")[0]]
    a_1, a_2 = math.pi / 4 * bore**2, math.pi / 4 * (bore**2 - rod**2)
    return step.signals[f"{prefix}_pA"] * a_1 - step.signals[f"{prefix}_pB"] * a_2


def test_the_flap_holds_the_load_on_the_rod_side(started):
    # The load is toward - flap, which extends the rod: the rod side (pB) holds it.
    _, step = started
    force = -6239.0 / (0.14 * math.cos(math.radians(1.216)))   # retract is + flap
    assert force < 0.0
    for prefix in ("flap_P", "flap_S"):
        assert step.signals[f"{prefix}_pB"] > step.signals[f"{prefix}_pA"]
        assert _left_force(step, prefix) == pytest.approx(force, rel=0.05)


def test_the_rakes_and_the_yaws_hold_their_loads():
    # A load toward - rake retracts the rod, and one toward + yaw extends it (README).
    # The balance is that of the mean over 0.5 s in steps of 1 ms, so it does not need rods at
    # rest: the mean of `m_eq a` over many periods of an oscillation is zero. With the loop before
    # 2026-12-23 the rake had one, of 82 Hz, in which the mass at the rod took up to 5400 N.
    loads = {**LOADS, "yaw_port": 1000.0, "yaw_stbd": -1000.0}
    rake = 4310.0 / (0.98 * math.cos(math.radians(0.434)))
    expected = {"rake_P": rake, "rake_S": rake, "yaw_P": -1000.0 / 0.25, "yaw_S": 1000.0 / 0.25}
    for drive, _ in _started(loads=loads):
        steps = [drive.step(TRIM, loads, 0.001) for _ in range(500)]
        for prefix, force in expected.items():
            mean = math.fsum(_left_force(step, prefix) for step in steps) / len(steps)
            assert mean == pytest.approx(force, rel=0.05), prefix


def test_a_step_moves_only_its_side(started):
    drive, step = started
    references = {**TRIM, "flap_port": TRIM["flap_port"] + math.radians(5.0)}
    old = step.angles
    for _ in range(100):   # 1 s: ten times the time constant `t_ref` of the sheets
        step = drive.step(references, LOADS, 0.01)
    assert abs(_off_deg(step, references)["flap_port"]) < 0.02
    assert abs(_off_deg(step, old)["flap_stbd"]) < 0.1


def test_a_step_takes_its_loads(started):
    # The loads of `step` reach the FMU, each at its own actuator, with the angle of the step
    # before in the force.
    drive, step = started
    loads = {**LOADS, "flap_port": -3000.0}
    for _ in range(100):
        step = drive.step(TRIM, loads, 0.01)
    cos = 0.14 * math.cos(math.radians(1.216))
    assert _left_force(step, "flap_P") == pytest.approx(-3000.0 / cos, rel=0.05)
    assert _left_force(step, "flap_S") == pytest.approx(-6239.0 / cos, rel=0.05)


def test_the_force_uses_the_angle_of_the_step_before(started, monkeypatch):
    drive, step = started
    seen: list[tuple[str, float]] = []
    real = RodLink.force_n

    def force_n(self: RodLink, angle_rad: float, load_nm: float) -> float:
        seen.append((self.thing, angle_rad))
        return real(self, angle_rad, load_nm)

    monkeypatch.setattr(RodLink, "force_n", force_n)
    references = {**TRIM, "flap_port": TRIM["flap_port"] + math.radians(5.0)}
    for _ in range(3):
        before = step.angles
        seen.clear()
        step = drive.step(references, LOADS, 0.01)
        assert dict(seen) == dict(before)
        assert before["flap_port"] != references["flap_port"]


def _bits(step: DriveStep) -> dict[str, str]:
    return {name: value.hex() for name, value in (*step.angles.items(), *step.signals.items())}


def test_two_drives_are_bit_equal():
    # The two are open at the same time: an FMU with common state would differ.
    references = {**TRIM, "rake_port": TRIM["rake_port"] + math.radians(1.0)}
    a, b = _drive(), _drive()
    try:
        assert _bits(a.start(TRIM, LOADS)) == _bits(b.start(TRIM, LOADS))
        for _ in range(20):
            assert _bits(a.step(references, LOADS, 0.01)) == _bits(b.step(references, LOADS, 0.01))
    finally:
        a.close()
        b.close()


def test_a_drive_after_close_raises(folder, instances):
    drive = _drive(settle_s=0.01)
    assert not list(folder.iterdir())   # the constructor unpacks nothing
    drive.start(TRIM, LOADS)
    assert list(folder.iterdir())
    assert len(instances) == 1
    drive.close()
    assert not list(folder.iterdir())
    assert not instances
    drive.close()
    with pytest.raises(DriveFault, match="closed"):
        drive.step(TRIM, LOADS, 0.01)
    with pytest.raises(DriveFault, match="closed"):
        drive.start(TRIM, LOADS)


def test_a_drive_that_did_not_start(folder):
    drive = _drive()
    with pytest.raises(DriveFault, match="start"):
        drive.step(TRIM, LOADS, 0.01)
    drive.close()
    assert not list(folder.iterdir())


def test_a_second_start_is_refused():
    for drive, _ in _started(settle_s=0.01):
        with pytest.raises(DriveFault, match="one time"):
            drive.start(TRIM, LOADS)


def test_a_model_that_stops_is_a_fault_with_its_text(started, capfd, monkeypatch):
    # The FMU gives the status "ok" for a step in which its simulation stopped; only its message
    # tells it.
    drive, _ = started
    with monkeypatch.context() as patch:
        _break_the_input(patch)
        with pytest.raises(DriveFault, match="singular.*Simulation was stopped") as first:
            drive.step(TRIM, LOADS, 0.01)
    # The FMU gives no message for the next step: the drive must keep the fault.
    for _ in range(2):
        with pytest.raises(DriveFault) as later:
            drive.step(TRIM, LOADS, 0.01)
        assert later.value.message == first.value.message
    assert capfd.readouterr() == ("", "")


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("place", ["reference", "load"])
def test_an_input_that_is_not_finite_is_a_fault_that_names_the_thing(place, value):
    bad = {"rake_stbd": value}
    references, loads = (TRIM | bad, LOADS) if place == "reference" else (TRIM, LOADS | bad)
    for drive, _ in _started(settle_s=0.01):
        with pytest.raises(DriveFault, match="rake_stbd"):
            drive.step(references, loads, 0.01)
        with pytest.raises(DriveFault, match="rake_stbd"):   # also a fault that stays
            drive.step(TRIM, LOADS, 0.01)


def test_a_start_with_an_input_that_is_not_finite_closes_the_drive(folder, instances):
    drive = _drive()
    with pytest.raises(DriveFault, match="flap_port"):
        drive.start(TRIM, {**LOADS, "flap_port": math.inf})
    assert not list(folder.iterdir()) and not instances
    with pytest.raises(DriveFault, match="closed"):
        drive.start(TRIM, LOADS)


@pytest.mark.parametrize("dt_s", [math.nan, math.inf, 0.0, -0.01])
def test_a_time_step_that_is_not_above_zero_is_a_fault(dt_s, monkeypatch):
    from fmpy.fmi2 import FMU2Slave

    for drive, _ in _started(settle_s=0.01):
        with monkeypatch.context() as patch:
            # The FMU must not get such a step: with NaN it does not come back.
            patch.setattr(FMU2Slave, "doStep", lambda *args, **kwargs: None)
            with pytest.raises(DriveFault, match="dt_s"):
                drive.step(TRIM, LOADS, dt_s)


def test_a_start_that_fails_leaves_nothing(folder, instances, monkeypatch):
    here = os.getcwd()
    drive = _drive()
    with monkeypatch.context() as patch:
        _break_the_input(patch)
        with pytest.raises(DriveFault, match="singular"):
            drive.start(TRIM, LOADS)
    assert not list(folder.iterdir())
    assert not instances
    with pytest.raises(DriveFault, match="closed"):
        drive.step(TRIM, LOADS, 0.01)
    drive.close()

    from fmpy import fmi1

    def broken(path: str) -> None:
        raise OSError("no library")

    monkeypatch.setattr(fmi1.cdll, "LoadLibrary", broken)
    drive = _drive()
    with pytest.raises(DriveFault, match="no library"):
        drive.start(TRIM, LOADS)
    assert not list(folder.iterdir())
    assert os.getcwd() == here   # FMPy changes the current folder before it loads the library
    drive.close()


GROWTH = """
import sys
from pathlib import Path
from hydrosandbox.plant.fmu_drive import FmuDrive
from tests.plant.test_fmu_drive import LOADS, SIX, TRIM

def anonymous_mb():
    [line] = [text for text in Path("/proc/self/status").read_text().splitlines()
              if text.startswith("RssAnon:")]
    return int(line.split()[1]) / 1024.0

def starts(count):
    for _ in range(count):
        drive = FmuDrive(sys.argv[1], SIX, internal_step_s=5e-5, settle_s=0.01)
        drive.start(TRIM, LOADS)
        drive.close()

starts(5)   # the first library stays loaded, and the allocator gets its first blocks
before = anonymous_mb()
starts(15)
print((anonymous_mb() - before) / 15)
"""
"""It prints the growth of the memory in MB for each start and close of the FMU `argv[1]`."""


def test_a_closed_drive_leaves_no_model_in_the_memory():
    # The wrapper that Hopsan makes keeps its model after `fmi2FreeInstance`: 2.7 MB for each start.
    # `tools/fmu/cc/g++` of the hydraulics patches it: 0.001 MB (200 starts, 2026-12-24). The limit
    # is a choice. A new process: in a used one, free blocks can hide a leak, and other threads can
    # add memory.
    done = subprocess.run([sys.executable, "-c", GROWTH, str(FMU)], cwd=ROOT, capture_output=True,
                          text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert float(done.stdout) < 0.5


def test_a_drive_prints_nothing(capfd):
    for drive, _ in _started(settle_s=0.05):
        drive.step(TRIM, LOADS, 0.01)
    assert capfd.readouterr() == ("", "")


@pytest.mark.parametrize("change, text", [
    ({"fmu": FMU.with_name("none.fmu")}, "none.fmu"),
    ({"fmu": FMU.parent}, "not a file"),
    ({"links": (FLAP, RodLink("x", "elevator", 0.1, 0.1, True))}, "elevator_ref_in"),
    ({"links": (FLAP, RodLink("flap_port", "flap_S", 0.14, 0.2, True))}, "flap_port"),
    ({"links": (FLAP, RodLink("flap_stbd", "flap_P", 0.14, 0.2, True))}, "flap_P"),
    ({"internal_step_s": 0.0}, "internal_step_s"),
    ({"internal_step_s": math.nan}, "internal_step_s"),
    ({"internal_step_s": 0.0101}, "internal_step_s.*0.01 s"),
    ({"internal_step_s": 1.0}, "internal_step_s.*0.01 s"),
    ({"settle_s": 0.0}, "settle_s"),
    ({"settle_s": -1.0}, "settle_s"),
])
def test_refused(change, text):
    given = {"fmu": FMU, "links": SIX, "internal_step_s": 5e-5, "settle_s": 2.0, **change}
    with pytest.raises(InvalidDefinition, match=text):
        FmuDrive(given.pop("fmu"), given.pop("links"), **given)


@pytest.mark.parametrize("lever_m, end_rad", [(0.0, 0.2), (-0.1, 0.2), (math.nan, 0.2),
                                              (0.1, math.inf)])
def test_a_link_with_a_bad_value_is_refused(lever_m, end_rad):
    with pytest.raises(InvalidDefinition):
        RodLink("flap_port", "flap_P", lever_m, end_rad, True)


def test_a_file_that_is_not_an_fmu_is_a_fault(tmp_path):
    path = tmp_path / "text.fmu"
    path.write_text("text")
    with pytest.raises(DriveFault, match=r"text\.fmu"):
        FmuDrive(path, SIX, internal_step_s=5e-5, settle_s=2.0)


FAILURES = {
    **{f"{kind}_{side}_enable": {"off": InputFailure(f"{kind}_{letter}_off_in", 1.0, "is off")}
       for kind in ("flap", "rake", "yaw") for side, letter in (("port", "P"), ("stbd", "S"))},
    "pump": {"off": InputFailure("pump_off_in", 1.0, "gives no flow")},
    "flap_port": {"valve_high": InputFailure("flap_P_stuck_in", -1.0, "x"),
                  "valve_low": InputFailure("flap_P_stuck_in", 1.0, "x")},
    "rake_port": {"valve_high": InputFailure("rake_P_stuck_in", 1.0, "x")},
    "yaw_port": {"valve_high": InputFailure("yaw_P_stuck_in", 1.0, "x"),
                 "valve_low": InputFailure("yaw_P_stuck_in", -1.0, "x")},
}


def _flown(failed: Mapping[str, str], seconds: float, *, settle_s: float = 2.0) -> DriveStep:
    """The angles after `seconds` at the trim loads with the failures `failed` from the start."""
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=settle_s, failures=FAILURES)
    try:
        step = drive.start(TRIM, LOADS)
        for name, mode in failed.items():
            drive.fail(name, mode)
        for _ in range(round(seconds / 0.01)):
            step = drive.step(TRIM, LOADS, 0.01)
        return step
    finally:
        drive.close()


def _deg(step: DriveStep, thing: str) -> float:
    return math.degrees(step.angles[thing])


def _on(drive: FmuDrive, loads: dict[str, float], steps: int) -> DriveStep:
    """The last of `steps` steps of 0.01 s."""
    for _ in range(steps - 1):
        drive.step(TRIM, loads, 0.01)
    return drive.step(TRIM, loads, 0.01)


LIFT_OFF = {f"{kind}_{side}_enable": "off" for kind in ("flap", "rake") for side in ("port", "stbd")}


def test_servo_valves_with_no_enable_move_the_flaps_and_the_rakes_to_their_low_ends():
    step = _flown(LIFT_OFF | {"yaw_port_enable": "off", "yaw_stbd_enable": "off"}, 4.0)
    for side in ("port", "stbd"):
        assert _deg(step, f"flap_{side}") == pytest.approx(-9.0, abs=0.1)
        assert _deg(step, f"rake_{side}") == pytest.approx(-4.0, abs=0.1)
        assert _deg(step, f"yaw_{side}") == pytest.approx(0.0, abs=0.5)


def test_with_no_oil_pressure_the_load_moves_the_flaps_to_their_low_ends():
    """The pump is off and the accumulator is empty before the valves lose their enable."""
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=2.0, failures=FAILURES)
    try:
        drive.start(TRIM, LOADS)
        drive.fail("pump", "off")
        step = _on(drive, LOADS, 1000)
        assert step.signals["p_junction"] < 10e5
        assert _deg(step, "flap_port") > 0.5
        for name, mode in LIFT_OFF.items():
            drive.fail(name, mode)
        step = _on(drive, LOADS, 200)
    finally:
        drive.close()
    for side in ("port", "stbd"):
        assert _deg(step, f"flap_{side}") == pytest.approx(-9.0, abs=0.1)
        assert _deg(step, f"rake_{side}") < TRIM_DEG["rake"] - 0.5


def test_a_stuck_servo_valve_moves_its_thing_to_the_end_of_the_mode():
    high = _flown({"flap_port": "valve_high", "rake_port": "valve_high"}, 0.2)
    assert _deg(high, "flap_port") > TRIM_DEG["flap"] + 4.0
    assert _deg(high, "rake_port") > TRIM_DEG["rake"] + 0.5
    assert _deg(high, "flap_stbd") == pytest.approx(TRIM_DEG["flap"], abs=0.3)
    assert _deg(_flown({"flap_port": "valve_low"}, 0.2), "flap_port") < TRIM_DEG["flap"] - 4.0


def test_a_valve_with_no_enable_takes_back_a_flap_that_its_electronics_drive_high():
    """The enable wins over the failure, and at once: the spool is not past its stop."""
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=2.0, failures=FAILURES)
    try:
        drive.start(TRIM, LOADS)
        drive.fail("flap_port", "valve_high")
        high = _on(drive, LOADS, 20)
        drive.fail("flap_port_enable", "off")
        largest = max(_deg(drive.step(TRIM, LOADS, 0.01), "flap_port") for _ in range(10))
        step = _on(drive, LOADS, 290)
    finally:
        drive.close()
    assert _deg(high, "flap_port") > TRIM_DEG["flap"] + 4.0
    assert largest < _deg(high, "flap_port") + 0.5
    assert _deg(step, "flap_port") == pytest.approx(-9.0, abs=0.1)


@pytest.mark.parametrize(("mode", "load_nm"), [("valve_high", 3000.0), ("valve_high", -3000.0),
                                               ("valve_low", 3000.0), ("valve_low", -3000.0)])
def test_a_yaw_whose_valve_loses_its_enable_stays_where_it_is(mode: str, load_nm: float):
    """3 kN m is about the largest yaw load of the flights. The yaw must stop where it is, with the
    load in the two directions, and then move by the leakage of the valve only. The other yaw
    must not move."""
    loads = {**LOADS, "yaw_port": load_nm, "yaw_stbd": load_nm}
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=2.0, failures=FAILURES)
    try:
        drive.start(TRIM, loads)
        drive.fail("yaw_port", mode)
        step = _on(drive, loads, 20)
        sign = 1.0 if mode == "valve_high" else -1.0
        assert 2.0 < sign * _deg(step, "yaw_port") < 10.0
        drive.fail("yaw_port_enable", "off")
        stopped = _on(drive, loads, 10)
        assert sign * (_deg(stopped, "yaw_port") - _deg(step, "yaw_port")) < 1.5
        last = _on(drive, loads, 150)
    finally:
        drive.close()
    assert _deg(last, "yaw_port") == pytest.approx(_deg(stopped, "yaw_port"), abs=0.7)
    assert _deg(last, "yaw_stbd") == pytest.approx(0.0, abs=0.3)


def test_a_pump_that_is_off_empties_the_accumulator():
    signals = [_flown(failed, 1.0).signals for failed in ({}, {"pump": "off"})]
    assert signals[1]["q_pump"] < 0.01 * signals[0]["q_pump"]
    assert signals[1]["p_acc"] < signals[0]["p_acc"]


def test_a_failure_with_an_input_that_the_fmu_does_not_have_is_refused():
    with pytest.raises(InvalidDefinition, match="has no variable x_in"):
        FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=2.0,
                 failures={"pump": {"off": InputFailure("x_in", 1.0, "x")}})


def test_the_load_law_at_the_rod_is_the_load_of_the_motion() -> None:
    """The force that the mass block of the FMU makes from the four inputs, at a position, a speed
    and an acceleration of the rod, is the load law at the angle: by virtual work, as
    `RodLink.force_n`. The lever arm is held at the angle of the start of the step."""
    law = LoadLaw(LoadSlopes(-9e3, -2e3, -30.0), rate_rad_s=0.2, accel_rad_s2=-3.0)
    for link, angle in ((FLAP, 0.05), (RAKE, -0.02), (YAW, 0.3)):
        force, mass, damp, stiff = link.law(angle, 700.0, law)
        assert min(mass, damp, stiff) > 0.0
        arm = link.lever_m * math.cos(angle) * (-1.0 if link.retract_is_plus else 1.0)
        x, v, a = link.rod_m(angle) + 1e-4, 0.03, 2.0
        load = 700.0 - 9e3 * 1e-4 / arm - 2e3 * (v / arm - 0.2) - 30.0 * (a / arm + 3.0)
        assert force + stiff * x + damp * v + mass * a == pytest.approx(-load / arm)
        assert link.law(angle, 700.0, None) == (link.force_n(angle, 700.0), 0.0, 0.0, 0.0)


def _loose_yaw(inside: bool) -> float:
    """The largest angle in deg of a yaw with no oil pressure, pushed by 3 kN m, in water with the
    slopes of the POC but 8 times its inertia; the load goes in with or without its law."""
    off = {"pump": "pump_off_in", **{link.thing: f"{link.prefix}_off_in" for link in SIX}}
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=1.0, failures={
        name: {"off": InputFailure(value, 1.0, "is off")} for name, value in off.items()})
    dt, slopes = 0.0125, LoadSlopes(10.8e3, -304.0, -27.0)
    try:
        start = drive.start(TRIM, LOADS).angles["yaw_port"]
        for name in off:
            drive.fail(name, "off")
        for _ in range(320):   # 4 s: the chambers lose their oil
            start = drive.step(TRIM, LOADS, dt).angles["yaw_port"]
        before = last = now = start
        size = 0.0
        for step in range(80):
            rate, accel = (now - last) / dt, (now - 2.0 * last + before) / dt**2
            load = (3000.0 * min(step * dt / 0.1, 1.0) + slopes.per_rad * (now - start)
                    + slopes.per_rad_s * rate + slopes.per_rad_s2 * accel)
            laws = {"yaw_port": LoadLaw(slopes, rate, accel)} if inside else {}
            out = drive.step(TRIM, {**LOADS, "yaw_port": load}, dt, laws)
            before, last, now = last, now, out.angles["yaw_port"]
            size = max(size, abs(now - start))
        return math.degrees(size)
    finally:
        drive.close()


def test_the_load_law_keeps_a_loose_yaw_calm() -> None:
    """Held over the step, the load of a water inertia above that of the rod makes the yaw swing
    from end to end; with its law in the model it does not (measured 2027-01-01: 15.7 and 1.3 deg)."""
    assert _loose_yaw(inside=False) > 10.0
    assert _loose_yaw(inside=True) < 4.0
