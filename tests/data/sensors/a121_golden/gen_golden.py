"""Regenerate golden_a121_distance.npz: IQ sweeps plus the outputs of the Python
reference estimators (a212sim.proc) that a121_distance.c must reproduce.

a212sim is not on this branch: it lives in tools/a212sim on the A212 branch of
fcs-radar-firmware (a checkout of that branch, <a212sim> below). Run with its venv:
    JAX_PLATFORMS=cpu <a212sim>/.venv/bin/python gen_golden.py

Frames: 3000 of the experiments/a121_firmware.py scenario, then 200 with a 2h
(water-hull-water) echo and 200 with static clutter at 0.35 m. The tracker is
called sequentially over the concatenation (the segment joins exercise
coast / re-acquisition).
"""
import os

import numpy as np

from a212sim.jaxsim import JaxA212Simulator
from a212sim.proc import A121TrackedPeak, a121_firmware, a121_first_peak
from a212sim.radar import RadarConfig
from a212sim.scenario import default_scenario
from a212sim.sea import DirectionalSea

N_MAIN, N_EXTRA = 3000, 200

cfg = RadarConfig(profile=3, prf_mhz=20.8, tx_mask=0b100, rx_mask=0b0100, hwaas=40,
                  start_m=0.45, num_points=120, step_length=4, sweeps_per_frame=1,
                  sweep_rate_hz=329.0, frame_rate_hz=329.0, check_timing=False)
sc = default_scenario(radar=cfg, duration=12.0)
fr = cfg.frame_rate_hz
t0s = sc.t_start + np.arange(int(sc.duration * fr)) / fr


def sweeps(n, **kw):
    sim = JaxA212Simulator(cfg, DirectionalSea(sc.sea), sc.motion, seed=sc.seed, batch=64, **kw)
    iq, _ = sim.frames(t0s[:n])
    return np.asarray(iq[:, 0, :, 0])


x = np.concatenate([sweeps(N_MAIN),
                    sweeps(N_EXTRA, hull_bounce_db=-4),
                    sweeps(N_EXTRA, clutter=[(0.0, 0.35, 0.0, -6.0)])])
rng = cfg.ranges
iq = np.stack([x.real, x.imag], -1).astype(np.float32)
# the reference sees exactly the float32 samples the C code gets
xs = (iq[..., 0] + 1j * iq[..., 1]).astype(np.complex64)

am = [a121_firmware(s, rng) for s in xs]
trk = A121TrackedPeak()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_a121_distance.npz")
np.savez_compressed(
    out, iq=iq, start_m=np.float32(rng[0]), step_m=np.float32(rng[1] - rng[0]),
    dist_argmax=np.array([a[0] for a in am]), amp_argmax=np.array([a[1] for a in am]),
    dist_nearest=np.array([a121_first_peak(s, rng, rel_level=0.3)[0] for s in xs]),
    dist_track=np.array([trk(s, rng) for s in xs]))
print(out, iq.shape)
