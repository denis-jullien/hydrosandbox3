"""The run file of the SiFly: the craft of the ROS plant node and of the controller of the owner
(SiFly design 5.11 and 5.12).

    run = hs.plant.load_run("vessels/sifly/plant.py")   # needs HS_STORE

It loads the craft file `sifly.py` beside it (T1, way C: the welded elevator with the two moving
panels), builds the simulator with a sensor suite of the three sensor parts of the craft file and
the kept drag tables, and trims the craft in straight flight at 6 m/s and a height of 0.20 m.
The environment variable `HS_STORE` gives the folder of the store with the kept drag tables of
the SiFly (the solve of the craft file has `tables="kept"`).

The A121 values of the real board are open (design open point O5). Each value below has its
origin, or the words "no source".
"""

import math
import os
from pathlib import Path

import numpy as np

import hydrosandbox as hs

HERE = Path(__file__).resolve().parent
SPEED_MS = 6.0  # the trim speed of the S2 definition (design 5.12: P/definition.py:18)
HEIGHT_M = 0.20  # the trim height of the S2 definition (design 5.12: P/definition.py:20)


def echo_width_m() -> float:
    """The standard deviation of the echo after the depth filter, as `tests/sensors/test_a121.py`
    computes it: the profile 3 envelope (FWHM of a212sim, SDK docs) and the triangle of the depth
    filter of the golden run (27 taps of 10 mm), added as variances (a Gaussian approximation of
    the filtered echo). The two numbers are written here: a file of `vessels/` does not read
    `tests/data`. A copy of `vessels/minipoc/plant.py`: a run file imports no other run file."""
    # FWHM 0.080 m: `profile3_fwhm_m` of tests/data/sensors/a212sim_a121.json (a212sim
    # radar.py, PROFILE_FWHM_MM[3], "measured amplitude FWHM of the range response per profile
    # (SDK docs)").
    envelope = 0.080 / (2.0 * math.sqrt(2.0 * math.log(2.0)))
    # The weights of `a121_distance_init` with step_length_points 4 and peak_width_points 104
    # (firmware drivers/a121/a121_distance.c; tests/a121_golden.py `depth_filter`): a triangle of
    # (104 // 4) | 1 = 27 taps that sums to 1, in float32 and in the order of the sums of the C
    # code, so that the width has the bits of the test value.
    taps = (104 // 4) | 1
    mid = (taps + 1) // 2
    w = np.array([i + 1 if i < mid else taps - i for i in range(taps)], dtype=np.float32)
    total = np.float32(0.0)
    for v in w:
        total = np.float32(total + v)
    weights = (w / total).astype(np.float32).astype(np.float64)
    offsets = (np.arange(taps) - taps // 2) * 0.01  # the range step 10 mm of the golden run
    return math.sqrt(envelope**2 + float(np.sum(weights * offsets**2)))


def a121(name: str) -> hs.A121Model:
    """The A121 model of the radar part `name`, with the settings of the A121 tests and of the
    sensors gate (`tests/sensors/test_a121.py`; sensors design 10.3, call 36: test values, the
    model has no default for them). A copy of `vessels/minipoc/plant.py`, with the start of the
    range grid of the SiFly."""
    return hs.A121Model(
        name, name,
        # About 380 Hz: the firmware measures the frame period over 16 frames and runs 5 % under
        # it (sensors design 6.4, step 1; the value of the real boat is open, design 9).
        frame_period_s=1 / 380,
        frame_measure_s=0.001,  # a frame measurement time of 1 ms: a test value, no source
        # The E-plane half angle 26.5 deg: the beam 53 deg E-plane of the A121 datasheet, table 8.
        footprint=hs.Footprint(half_angle_deg=26.5),
        # The range grid: the window of the golden run of the tracker is 10 mm x 120 points
        # (tests/data/sensors/SOURCE.md). The start 0.10 m: no source: the radars are at the
        # board underside, so the range at the trim height is 0.20 m; open point O5 of the
        # design (ruling PR4).
        start_m=0.10,
        step_m=0.01,
        num_points=120,
        # The standard deviation of the per-frame clearance error of the A121 emulation
        # (a212sim, `clr_rmse_debiased` 0.014788 m), rounded.
        range_noise_m=0.01479,
        echo_width_m=echo_width_m(),
        # The SNR of the golden configuration (a212sim: 25 dB at HWAAS 1 plus 10 log10(40),
        # 41.02 dB, rounded to 41 dB) as an amplitude below the peak of calm water at normal
        # incidence. It leaves out the gain of the depth filter (sensors design 10.3, call 36).
        noise_floor=10 ** (-41 / 20),
        saturation_amplitude=100.0,  # no source: the echoes never reach it (never saturated)
    )


loaded = hs.load(HERE / "sifly.py", params={})  # T1 (dt 5 ms), way C
if loaded.solve is None:
    raise hs.InvalidDefinition(f"{HERE / 'sifly.py'} has no solve settings")
craft, solve = loaded.craft, loaded.solve
store_folder = os.environ.get("HS_STORE")
if not store_folder:
    raise hs.InvalidDefinition(
        "the run file of the SiFly needs the kept drag tables: set the environment variable "
        "HS_STORE to the folder of a store that has them (scripts/make_tables.py makes them)")

# The sensors are parts of sifly.py: the radars a121_left and a121_right at body (0, -+0.15, 0),
# the board underside, beam down, and the VN-300 vn300. At the trim (height 0.20 m, roll 0) a
# radar is 0.20 m above calm water, in the range window (from 0.10 m). The VN-300 settings are
# the defaults of hs.Vn300Model: the VN-300 datasheet and user manual UM005, section 3 (sensors
# design, section 4); the defaults with no source are listed in tests/data/sensors/SOURCE.md.
suite = hs.SensorSuite(
    (a121("a121_left"), a121("a121_right"), hs.Vn300Model("vn300", "vn300")),
    seed=1)  # the seed of the MiniPOC run file (the sensors gate of 2026-12-15); no source
sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(Path(store_folder)),
               sensors=suite)

# The trim (design 5.12): the speed and the height are pinned, the starboard panel command
# follows the port panel command; the unknowns are the pitch, elevator_p_cmd and shaft_cmd
# (the rows force_z, moment_y and force_x: the propeller has an `OpenWater` record).
panel_p = craft.thing("elevator_p", hs.MovingPanel)
panel_s = craft.thing("elevator_s", hs.MovingPanel)
trim = sim.trim_problem(motion=hs.STRAIGHT, ties={panel_s.command: panel_p.command}).solve(
    {hs.flight.speed: SPEED_MS, hs.flight.height: HEIGHT_M})

# The controller contract (design 5.3 and 5.11), in the contract order: the true state, the two
# panel angles, the shaft speed and the applied commands (the command of the step that made the
# record; controller design 6.1 item 3, D4: 19 states); the three commands; all scales 1 (rad,
# rad/s, rev/s, m, m/s). The controller period 50 ms is the value of the owner: 10 steps of 5 ms.
STATES = (
    *(hs.plant.StateEntry(name, 1.0) for name in hs.plant.TRUTH_NAMES),  # x0 to x12
    hs.plant.StateEntry("elevator_p.angle", 1.0),                        # x13
    hs.plant.StateEntry("elevator_s.angle", 1.0),                        # x14
    hs.plant.StateEntry("shaft.speed", 1.0),                             # x15
    hs.plant.StateEntry("elevator_p_cmd.applied", 1.0),                  # x16
    hs.plant.StateEntry("elevator_s_cmd.applied", 1.0),                  # x17
    hs.plant.StateEntry("shaft_cmd.applied", 1.0),                       # x18
)
CONTROLS = (
    hs.plant.ControlEntry("elevator_p_cmd", 1.0),
    hs.plant.ControlEntry("elevator_s_cmd", 1.0),
    hs.plant.ControlEntry("shaft_cmd", 1.0),
)
run = hs.plant.Run(sim, trim, states=STATES, controls=CONTROLS, controller_period_s=0.05)
