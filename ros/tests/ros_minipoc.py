"""The run of the plant node tests: the frozen typed MiniPOC of `tests/trim_craft.py` with a
VN-300 part and a suite of one A121 (on `radar_port`) and one VN-300, and its trim (the recipe of
`tests/plant/test_core.py`). The simulator and the trim are made one time for the process (a trim
on the GPU engine takes some seconds); `run()` gives a new `Run` of them each time.

A run file of the tests (`run_file`) gives `run()` of this module. `load_run` runs the run file
again for each node, but Python imports this module one time, so each node of a test session flies
the same simulator. In one test only one plant node steps it, and each `Plant` makes its own state
of the trim; the stand-in and the controller only read the command of the trim. A node in another
process (the launch test) makes its own simulator and trim.
"""

import functools
from pathlib import Path

from built_crafts import typed_project
from trim_craft import TrimSetup, solve

import hydrosandbox as hs
from hydrosandbox.plant import TRUTH_NAMES, ControlEntry, Run, StateEntry

HERE = Path(__file__).resolve().parent
REPO_TESTS = HERE.parents[1] / "tests"


@functools.cache
def made() -> tuple[hs.Simulator, hs.Trim]:
    """The simulator and its trim (module docstring)."""
    project = typed_project("minipoc")
    # The place of the VN-300 has no source: the test place of tests/plant/test_core.py.
    craft = project.craft.with_parts(hs.Vn300("imu", (1.0, 0.0, -0.3)))
    suite = hs.SensorSuite((_a121("radar_port"), hs.Vn300Model("imu", "imu")), seed=1)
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


def _a121(part: str) -> hs.A121Model:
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
steps of 5 ms per period. The stale limit is `stale_periods` 2 = 100 ms. The step counts of the
tests are written for it."""

CONTROL_SCALE = 2.0
"""The scale of each control of the test run (no source: a test value). A power of two, so
`value / scale` is exact: only the float32 of `MpcSetpoint.u` changes a value. With the controls
in the reverse order of the craft, a loop test sees a wrong order or a missing scale."""


def run(controller_period_s: float = TEST_PERIOD_S, applied: bool = False) -> Run:
    """A run of the simulator and the trim of `made()`, with the tables of the controller contract:
    the true state, then the angle of each joint and flap and the speed of each propeller (scale
    1), then with `applied` the applied command of each control in the order of the craft (scale
    1; 29 states); each control of the craft in the reverse order of the craft, scale
    `CONTROL_SCALE`."""
    sim, trim = made()
    things = tuple(
        StateEntry(str(thing.speed if isinstance(thing, hs.Propeller) else thing.angle))
        for thing in sim.craft.things()
    )
    commands = tuple(StateEntry(f"{control.name}.applied") for control in sim.craft.controls())
    return Run(
        sim, trim, controller_period_s=controller_period_s,
        states=(*(StateEntry(name) for name in TRUTH_NAMES), *things,
                *(commands if applied else ())),
        controls=tuple(ControlEntry(control.name, CONTROL_SCALE)
                       for control in reversed(sim.craft.controls())),
    )


def trim_command() -> tuple[tuple[str, ...], tuple[float, ...]]:
    """The names and the values of the command of the trim."""
    sim, trim = made()
    command = sim.command(trim)
    return (tuple(control.name for control in command.values),
            tuple(float(v) for v in command.values.values()))


def run_file(folder: Path, controller_period_s: float = TEST_PERIOD_S,
             applied: bool = False) -> Path:
    """A run file in `folder` that gives `run(controller_period_s, applied)` of this module."""
    path = folder / "run_minipoc.py"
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
        f"    return ros_minipoc.run({controller_period_s!r}, {applied!r})\n")
    return path

