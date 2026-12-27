"""The run of the plant node tests: the frozen typed MiniPOC of `tests/trim_craft.py` with a
VN-300 part and a suite of one A121 (on `radar_port`) and one VN-300, and its trim (the recipe of
`tests/plant/test_core.py`). The simulator and the trim are made one time for the process (a trim
on the GPU engine takes some seconds); `run()` gives a new `Run` of them each time.

A run file of the tests (`run_file`) gives `run()` of this module. `load_run` runs the run file
again for each node, but Python imports this module one time, so each node of a test session flies
the same simulator. In one test only one plant node steps it, and each `Plant` makes its own state
of the trim. A plant node in another process (the launch test) makes its own simulator and trim.

The MiniPOC of these tests has no section table and no free surface, so it cannot have a
ventilation rule. The tests of the ventilation use `boat_run` (`boat_run_file`): the reference
boat with its struts through the surface, `ventilation="off"`, as the fixture `ventilated` of
`tests/plant/test_core.py` but with its actuators.
"""

import functools
from collections.abc import Mapping
from pathlib import Path

from built_crafts import typed_project
from lag_drive import DriveMaker, LagDrive
from trim_craft import TABLES, TrimSetup, boat_craft, boat_solve, solve

import hydrosandbox as hs
from hydrosandbox.plant import DriveStep, Run

HERE = Path(__file__).resolve().parent
REPO_TESTS = HERE.parents[1] / "tests"


@functools.cache
def made() -> tuple[hs.Simulator, hs.Trim]:
    """The simulator and its trim (module docstring)."""
    project = typed_project("minipoc")
    # The place of the VN-300 has no source: the test place of tests/plant/test_core.py.
    craft = project.craft.with_parts(hs.Vn300("imu", (1.0, 0.0, -0.3)))
    suite = hs.SensorSuite((a121("radar_port"), hs.Vn300Model("imu", "imu")), seed=1)
    sim = hs.build(craft, hs.mesh(craft, project.solve), project.solve, sensors=suite)
    flap, yaw = craft.thing("flap_port", hs.Flap), craft.thing("yaw_port", hs.Joint)
    pins = {hs.flight.speed: project.solve.reference_speed_ms, flap.command: 0.0,
            yaw.command: 0.0}
    rake = craft.thing("rake_port", hs.Joint).command
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: flap.command,
        craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
        craft.thing("rake_stbd", hs.Joint).command: rake,
        craft.thing("prop_stbd", hs.Propeller).command:
            craft.thing("prop_port", hs.Propeller).command,
    }
    return sim, solve(TrimSetup(sim, craft, pins, ties, rake)).trim


def a121(part: str) -> hs.A121Model:
    """An A121 on the radar part `part`, with the settings of `_model` of
    tests/sensors/test_a121.py (frame period 1/380 s, window 0.2 m + 120 x 10 mm, beam half angle
    26.5 deg, saturation 100). The noise, the echo width and the noise floor are rounded test
    values: the node tests check the topics and the stamps, not the values."""
    return hs.A121Model(
        part, part, frame_period_s=1.0 / 380.0, frame_measure_s=0.001,
        footprint=hs.Footprint(half_angle_deg=26.5), start_m=0.2, step_m=0.01, num_points=120,
        range_noise_m=0.0148, echo_width_m=0.035, noise_floor=10.0 ** (-41.0 / 20.0),
        saturation_amplitude=100.0)


TEST_PERIOD_S = 0.05
"""The controller period of the test runs (a test value, not the default 0.02 s of `Run`): 10
steps of 5 ms per period. The step counts of the tests are written for it."""


class CountDrive(LagDrive):
    """The test drive with no thing (the craft of `made()` has its actuators). Its signals are
    `"p"` = 1.0 and `"n"`, the count of its calls of `step`: the plant step that the signals
    belong to, so a test can tell a signal of another step."""

    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
        return DriveStep(super().start(angles, loads).angles, {"p": 1.0, "n": 0.0})

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float) -> DriveStep:
        done = super().step(references, loads, dt_s)
        return DriveStep(done.angles, {"p": 1.0, "n": float(len(self.steps))})


DRIVES: DriveMaker[CountDrive] = DriveMaker(lambda: CountDrive(()))
"""The maker of the drives of `run(drive=True)`. One for the process: a test clears `made` and
can set `_make` (with `monkeypatch`) for a drive that fails."""


def run(controller_period_s: float = TEST_PERIOD_S, drive: bool = False) -> Run:
    """A run of the simulator and the trim of `made()`; with `drive`, with a drive of `DRIVES`."""
    return Run(*made(), controller_period_s=controller_period_s,
               drive=DRIVES if drive else None)


@functools.cache
def boat_made() -> tuple[hs.Simulator, hs.Trim]:
    """The simulator and the trim of the ventilation tests (module docstring)."""
    setup = boat_craft(hs.reference_boat(), settings=boat_solve(
        free_surface="image", tables=hs.read_section_tables(TABLES / "boat")))
    setup = setup._replace(pins={**setup.pins, hs.flight.height: 0.15})
    return setup.sim, solve(setup).trim


def boat_run() -> Run:
    """A run of `boat_made()`."""
    return Run(*boat_made(), controller_period_s=TEST_PERIOD_S)


def boat_command() -> tuple[tuple[str, ...], tuple[float, ...]]:
    """The names and the values of the command of the trim of `boat_made()`."""
    return _command(*boat_made())


def trim_command() -> tuple[tuple[str, ...], tuple[float, ...]]:
    """The names and the values of the command of the trim."""
    return _command(*made())


def _command(sim: hs.Simulator, trim: hs.Trim) -> tuple[tuple[str, ...], tuple[float, ...]]:
    command = sim.command(trim)
    return (tuple(control.name for control in command.values),
            tuple(float(v) for v in command.values.values()))


def boat_run_file(folder: Path) -> Path:
    """A run file in `folder` that gives `boat_run()` of this module."""
    return _file(folder / "run_boat.py", "ros_minipoc.boat_run()")


def run_file(folder: Path, controller_period_s: float = TEST_PERIOD_S, drive: bool = False
             ) -> Path:
    """A run file in `folder` that gives `run(controller_period_s, drive)` of this module."""
    return _file(folder / "run_minipoc.py",
                 f"ros_minipoc.run({controller_period_s!r}, {drive!r})")


def _file(path: Path, call: str) -> Path:
    """Write the run file `path` that gives `call`."""
    path.write_text(
        '"""The run file of the plant node tests (ros/tests/ros_minipoc.py)."""\n'
        "import sys\n"
        f"for folder in ({str(REPO_TESTS)!r}, {str(HERE)!r}):\n"
        "    if folder not in sys.path:\n"
        "        sys.path.insert(0, folder)\n"
        "import ros_minipoc  # noqa: E402\n"
        "\n"
        "\n"
        "def run():\n"
        f"    return {call}\n")
    return path

