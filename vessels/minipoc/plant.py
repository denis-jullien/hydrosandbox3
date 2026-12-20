"""The run file of the MiniPOC: the test craft of the ROS plant node (ROS node design 5.1 and 9).

    run = hs.plant.load_run("vessels/minipoc/plant.py")   # needs HS_STORE

It loads the craft file `minipoc.py` beside it, adds a VN-300 part, builds the simulator
with a sensor suite and the kept drag tables, and trims the craft in straight flight at the
design trim of the FS2 controller (MiniPOC loop design 5.5,
`docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md`): 6 m/s, pitch 0, the flaps free
and tied, yaw 0, and the body origin at a height of 0.065 m, so that the origin of the FS2 model
is 0.20 m above calm water. The controller period is 0.05 s (10 steps of 0.005 s), the period of
the FS2 controller. The environment variable `HS_STORE` gives the folder of the store with the
kept drag tables of the MiniPOC (the solve of the craft file has `tables="kept"`).

This is a test craft only: no target craft flies today (design 9, "Still open"). The A121 and
VN-300 values of the real boat are open (sensors design, section 9). Each value below has its
origin, or the words "no source".
"""

import math
import os
from pathlib import Path

import numpy as np

import hydrosandbox as hs

HERE = Path(__file__).resolve().parent
SPEED_MS = 6.0  # the reference speed of the solve of minipoc.py (physical.py:43, the design speed)
# The origin of the FS2 MiniPOC model: the Gomboc point (0.85, 0, 0.135) (FS2
# fcs_vessels/minipoc/physical.py, GOMBOC_ORIGIN; Gomboc axes z up), in body axes (forward,
# starboard, down) from the body origin (the Gomboc origin) (MiniPOC loop design 3).
CONTROLLER_POINT_M = (0.85, 0.0, -0.135)
# The height of the FS2 model origin above calm water at the design trim of the controller (FS2
# fcs_vessels/minipoc/rom_definition.py, TRIM_HEIGHT, "chosen, 2026-10-18").
CONTROLLER_HEIGHT_M = 0.20
# The height of the body origin at pitch 0: a body point at down z is h - z above calm water, so
# h = 0.20 + (-0.135) = 0.065 m.
HEIGHT_M = CONTROLLER_HEIGHT_M + CONTROLLER_POINT_M[2]


def echo_width_m() -> float:
    """The standard deviation of the echo after the depth filter, as `tests/sensors/test_a121.py`
    computes it: the profile 3 envelope (FWHM of a212sim, SDK docs) and the triangle of the depth
    filter of the golden run (27 taps of 10 mm), added as variances (a Gaussian approximation of
    the filtered echo). The two numbers are written here: a file of `vessels/` does not read
    `tests/data`."""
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
    model has no default for them)."""
    return hs.A121Model(
        name, name,
        # About 380 Hz: the firmware measures the frame period over 16 frames and runs 5 % under
        # it (sensors design 6.4, step 1; the value of the real boat is open, design 9).
        frame_period_s=1 / 380,
        frame_measure_s=0.001,  # a frame measurement time of 1 ms: a test value, no source
        # The E-plane half angle 26.5 deg: the beam 53 deg E-plane of the A121 datasheet, table 8.
        footprint=hs.Footprint(half_angle_deg=26.5),
        # The range grid: the window of the golden run of the tracker is 10 mm x 120 points
        # (tests/data/sensors/SOURCE.md); the start 0.2 m is a test value, no source.
        start_m=0.2,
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


loaded = hs.load(HERE / "minipoc.py", params={})
if loaded.solve is None:
    raise hs.InvalidDefinition(f"{HERE / 'minipoc.py'} has no solve settings")
solve = loaded.solve
store_folder = os.environ.get("HS_STORE")
if not store_folder:
    raise hs.InvalidDefinition(
        "the run file of the MiniPOC needs the kept drag tables: set the environment variable "
        "HS_STORE to the folder of a store that has them (scripts/make_tables.py makes them)")

# The VN-300 part "imu", in body axes (forward, starboard, down): minipoc.py has no VN-300. Its
# place has no source (the place of the sensors gate of 2026-12-15, at the station of the radars).
craft = loaded.craft.with_parts(hs.Vn300("imu", (1.7901, 0.0, -0.3)))
# The two A121 radars are those of minipoc.py, radar_port and radar_stbd. minipoc.py writes
# z = +0.2019 m in its own axes (z up), so the radars are at body z = -0.2019 m (x 1.7901 m),
# 0.2019 m above the body origin. At the trim (height 0.065 m, pitch 0) a radar is
# 0.065 + 1.7901 sin(0) + 0.2019 cos(0) = 0.2669 m above calm water: in the range window (from
# 0.2 m to 0.2 + 120 x 0.01 = 1.4 m), 0.067 m above its start. Checked 2026-12-20
# (tests/plant/test_run.py): after 0.5 s each radar gives 151 MEASURED samples (39 others before
# them), mean 0.2675 m (port) and 0.2684 m (starboard), smallest 0.223 m: in the window.
# (Before, at the trim of 2026-12-15, height 0.15 m and pitch -0.0500 rad, a radar was
# 0.15 + 1.7901 sin(-0.05) + 0.2019 cos(-0.05) = 0.262 m above calm water.)
# The VN-300 settings are the defaults of hs.Vn300Model: the VN-300 datasheet and user manual
# UM005, section 3 (sensors design, section 4); the defaults with no source are listed in
# tests/data/sensors/SOURCE.md.
suite = hs.SensorSuite(
    (a121("radar_port"), a121("radar_stbd"), hs.Vn300Model("imu", "imu")),
    seed=1)  # the seed of the sensors gate of 2026-12-15; no source
sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(Path(store_folder)),
               sensors=suite)

# The trim: the design trim of the FS2 controller (module docstring). The two sides are tied
# (the recipe of tests/trim_craft.py); the pins are the speed, the height (the free surface
# "wave" of the solve needs a height pin), the pitch 0 and the port yaw 0. The flaps, the rakes
# and the propellers are free.
# The trim solves the rows force_x, force_z and moment_y. Measured 2026-12-20: the three lateral
# rows (the straight motion does not solve them) are left at force_y -0.075 N, moment_x
# +0.214 N m and moment_z -0.064 N m, above their tolerances (0.0054 N, 0.0056 N m); cause not
# measured. The trim has a "not symmetric" health line for each of them, and 9 "viscous:" build
# notes of the kept section tables. The trim of this file before (height 0.15 m, flap 0, pitch
# free) had the same 12 kinds of lines. These two kinds are accepted, and the two wake lines
# that the trims at other speeds have (controller rulings of 2026-12-20;
# `hs.plant.findings_of`); another line is a stop.
flap, yaw = craft.thing("flap_port", hs.Flap), craft.thing("yaw_port", hs.Joint)
ties = {
    craft.thing("flap_stbd", hs.Flap).command: flap.command,
    craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
    craft.thing("rake_stbd", hs.Joint).command: craft.thing("rake_port", hs.Joint).command,
    craft.thing("prop_stbd", hs.Propeller).command:
        craft.thing("prop_port", hs.Propeller).command,
}
trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(
    {hs.flight.speed: SPEED_MS, hs.flight.height: HEIGHT_M, hs.flight.pitch: 0.0,
     yaw.command: 0.0})

# The controller contract (design 9, decisions 2 and 4): the true state, then the angle of each
# joint and flap and the speed of each propeller; each control of the craft with scale 1 (rad and
# rev/s). The controller period 0.05 s is the sample period of the FS2 MiniPOC controller (FS2
# fcs_vessels/minipoc/control.py:93, SAMPLE; MiniPOC loop design 5.5), 10 steps of 0.005 s. The
# controller point is the origin of the FS2 model (CONTROLLER_POINT_M).
things = tuple(
    hs.plant.StateEntry(str(t.speed if isinstance(t, hs.Propeller) else t.angle))
    for t in craft.things()
)
run = hs.plant.Run(
    sim, trim,
    states=(*(hs.plant.StateEntry(name) for name in hs.plant.TRUTH_NAMES), *things),
    controls=tuple(hs.plant.ControlEntry(control.name, 1.0) for control in craft.controls()),
    controller_period_s=0.05,
    controller_point_m=CONTROLLER_POINT_M,
)
