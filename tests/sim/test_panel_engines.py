"""The moving panel on the Warp engine against the reference engine (SiFly design 8.4, "Warp
engine"; E-1).

The device geometry kernel gives the signed arm of a panel ring (design 8.3, `ring_arm_sign`).
A craft with no panel keeps the bits of its device arm: `tests/data/flap_wing_arm.npy` is a copy
of the device `flap_arm_m` of `tests/lattice_hinge.flap_wing(4)` made before the kernel change
(`_flap_wing_arm`; to write it again: `np.save(path, _flap_wing_arm(gpu))`).

The tests that run the GPU engine have the marker `gpu`. Body axes: +x forward, +y starboard,
+z down."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from lattice_hinge import flap_wing_mesh

from hydrosandbox.handles import Signal
from hydrosandbox.sim.simulator import default_wake_length_m
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.geometry import (
    StepGeometry,
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.solver.reference.step import FlowSettings

FLAP_WING_ARM = Path(__file__).parents[1] / "data" / "flap_wing_arm.npy"
"""The device `flap_arm_m` of `flap_wing(4)` before the kernel change of the signed arm."""
NU = np.array([6.0, 0.2, 0.3, 0.1, 0.2, 0.05])
"""The body velocities of the geometry cases (m/s, rad/s): plain values of the tests."""
ANGLE_RAD = 0.05
"""The flap or panel angle of the geometry cases: a plain value of the tests."""


def _device_geometry(gpu: Any, lay: Layout, angles: dict[Signal, float], dt_s: float
                     ) -> StepGeometry:
    """The geometry phase on the device of a first step at `NU` and `angles` (`write_inputs`,
    then `launch_geometry`), with the settings of `tests/solver/device/cases.craft`."""
    settings = FlowSettings(dt_s=dt_s, te_fraction=0.2,
                            wake_length_m=default_wake_length_m(lay), density_kgm3=1025.0,
                            wake_core=1.0, free_wake_m=None, free_surface="none")
    dl = device_layout(lay, gpu)
    inputs = step_inputs(dl, gpu)
    write_inputs(inputs, lay, NU, angles, {}, settings, 0.0, True)
    out = step_geometry(dl, gpu)
    launch_geometry(dl, inputs, out, gpu)
    return out


def _flap_wing_arm(gpu: Any) -> np.ndarray:
    """The device `flap_arm_m` (R,) fp32 of `flap_wing(4)` at the flap angle `ANGLE_RAD`."""
    craft, mesh, signal = flap_wing_mesh(4)
    lay = layout(craft, mesh)
    out = _device_geometry(gpu, lay, {signal: ANGLE_RAD}, mesh.solve.dt_s)
    return out.flap_arm_m.numpy()


@pytest.mark.gpu
def test_the_device_arm_of_a_craft_with_no_panel_keeps_its_bits(gpu):
    found = _flap_wing_arm(gpu)
    kept = np.load(FLAP_WING_ARM)
    assert found.dtype == kept.dtype == np.float32
    assert np.any(found > 0.0)
    assert np.array_equal(found, kept)
