"""The flow of the pods on the device: the twin of the reference engine (pods design, step 3) for
the MiniPOC at 6 m/s. A march with the motion of `cases.motion`, one with a gust, one in a sea with
the pods partly above the water, and two captive cases."""

from __future__ import annotations

import dataclasses
import functools

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.case.cases import SineGust
from hydrosandbox.sea import SeaFrame
from hydrosandbox.sim.appendages import appendages
from hydrosandbox.sim.body import quaternion, rotation
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, captive_solve, largest_span_m
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import RUN_BAND, band_error
from hydrosandbox.solver.device.step import DeviceEngine
from hydrosandbox.solver.pod_flow import pod_flow
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.sea_step import fit_points, sea_steps
from hydrosandbox.solver.surface import pose_of

from .cases import craft, motion

pytestmark = pytest.mark.gpu

STEPS = 10
GUST = SineGust(amplitude_ms=(0.0, 0.3, 0.5), wavelength_m=1.5)


@functools.cache
def _settings(free_surface: str) -> FlowSettings:
    made, mesh, lay, base = craft("minipoc")
    places = appendages(made, mesh, lay).places()
    length = STRAIGHT_WAKE_SPANS * largest_span_m(lay)
    return dataclasses.replace(base, free_surface=free_surface,
                               pods=pod_flow(lay, places, length, base.wake_core))


@functools.cache
def _engine(free_surface: str) -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    return DeviceEngine(lay, _settings(free_surface), mesh.solve.speed_range_ms[0],
                        mesh.solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


@pytest.mark.parametrize("name", ["motion", "gust", "sea"])
def test_a_march_with_pods_is_the_march_of_the_reference(name: str) -> None:
    _, _, lay, base = craft("minipoc")
    surface = "image" if name == "sea" else "none"
    settings, engine = _settings(surface), _engine(surface)
    moves = [motion(lay, i * base.dt_s, stop=False) for i in range(STEPS)]
    nu, angles = np.array([one[0] for one in moves]), [one[1] for one in moves]
    seas = poses = shift = gust = None
    if name == "sea":
        assert settings.pods is not None
        deep = float(settings.pods.places[0].nose_m[2])  # the axis of the pods at the plane
        frames = tuple(SeaFrame(np.array([6.0 * i * base.dt_s, 0.0, -deep]),
                                rotation(quaternion(0.02, 0.02)), i * base.dt_s)
                       for i in range(STEPS))
        sea = hs.Sea.regular(height_m=0.02, period_s=1.5, from_deg=0.0)
        seas = sea_steps(sea, frames, *fit_points(lay), "plane")
        poses = tuple(one.plane for one in seas)
        wet = settings.pods.wet(lay, {}, poses[0])
        assert np.all(wet > 0.05) and np.all(wet < 0.95), wet
    elif name == "gust":
        gust = GUST
        shift = np.array([[6.0 * i * base.dt_s, 0.0, 0.0] for i in range(STEPS)])

    def gust_at(points: np.ndarray, time_s: float) -> np.ndarray:
        assert shift is not None
        return GUST.velocity_ms(points + shift[round(time_s / base.dt_s)])

    flow = None if gust is None else gust_at
    want = march(lay, MarchInput(nu, tuple(angles), flow, poses=poses, seas=seas), settings)
    got = engine.march(nu, angles, gust, shift, poses=poses, seas=seas)
    off = band_error(got.part_wrench, want.part_wrench)
    bare = march(lay, MarchInput(nu, tuple(angles), flow, poses=poses, seas=seas),
                 dataclasses.replace(settings, pods=None))
    pods = band_error(bare.part_wrench, want.part_wrench)
    print(f"\n{name}: device against reference {off:.2e}, no pods against pods {pods:.2e}")
    assert len(got.time_s) == STEPS and off < RUN_BAND < 0.1 * pods


@pytest.mark.parametrize("surface", ["none", "image"])
def test_a_captive_case_with_pods_is_that_of_the_reference(surface: str) -> None:
    _, mesh, lay, _ = craft("minipoc")
    settings = _settings(surface)
    assert settings.pods is not None
    nu = np.array([6.0, 0.4, 0.2, 0.0, 0.05, 0.1])
    pose = None if surface == "none" else pose_of(-0.3, 0.05, 0.02)
    solve = dataclasses.replace(mesh.solve, free_surface=surface, wake_core=settings.wake_core,
                                density_kgm3=settings.density_kgm3)
    want = captive_solve(lay, solve, nu, {}, largest_span_m(lay), pose=pose, pods=settings.pods)
    got = _engine(surface).captive(nu, {}, pose=pose)
    off = band_error(got.part_wrench, want.loads.part_wrench)
    print(f"\ncaptive {surface}: {off:.2e}")
    assert off < RUN_BAND
