"""The ventilated strips on the device (ventilation design 7): the twin of the ventilated phase
`solve` of `reference.step.step`. The kernels are in `_ventilation_kernels`.

`DeviceEngine` makes `AirArrays` at build when the settings have section tables, a lift record and
a surface. A step with an `AirInput` runs a graph of its own, captured by
`DeviceEngine.capture_air` or at the first such step: a step with no air runs the graph with no
air. The launches of a ventilated step:

1. `launch_air_start`: the corrections `D` of the state into the right side of part A.
2. `AIR_PASSES` times `launch_air_pass` with `apply` True and a solve, then one with `apply`
   False.
3. `launch_air_out`: `D` and the margin into the packed output, `D` into the state.

With part B (`StripLift.mode` `"coupled"`) the wet lift of each pass is the read of its tables
(`lift.launch_coupling_pass` with `apply` False), and `D` is `CouplingArrays.incidence`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp

from hydrosandbox.solver.device._lift_kernels import coupling_residual, coupling_right
from hydrosandbox.solver.device._ventilation_kernels import air_out, air_pass
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import StepInputs
from hydrosandbox.solver.device.lift import (
    CouplingArrays,
    LiftTables,
    RingLiftArrays,
    launch_coupling_pass,
)
from hydrosandbox.solver.ventilation import AirInput
from hydrosandbox.solver.wave_table import G_MS2


@dataclass(frozen=True, eq=False)
class AirArrays:
    """The arrays of the ventilated strips, fp32. S strips.

    - `air`, `lower`, `upper`, `flap`, `thick`, `keep` (S,): the inputs of the step (`AirInput`,
      `StripFaces`); `thick` is int32, 1 for True; `keep` is 1 with no `AirInput.keep`.
    - `margin`, `d_alpha` (S,): the margin and the correction of the last pass; `incidence` (S,):
      the summed corrections `D`; `difference` (S,): `cl_t - cl_l` of part B. With part B the last
      two are the arrays of `CouplingArrays`.
    - `wet` (S,): the wet fraction of each strip.
    """

    air: wp.array
    lower: wp.array
    upper: wp.array
    flap: wp.array
    thick: wp.array
    keep: wp.array
    margin: wp.array
    d_alpha: wp.array
    incidence: wp.array
    difference: wp.array
    wet: wp.array


def air_values(dl: DeviceLayout) -> int:
    """The count of values in the packed output: `D` and the margin (S, each)."""
    return 2 * dl.strips


def air_arrays(dl: DeviceLayout, coupling: CouplingArrays | None, wet: wp.array, device: Any
               ) -> AirArrays:
    """New arrays for `dl`, all 0. `wet`: the wet fraction of the strips of the cut."""

    def values() -> wp.array:
        return wp.zeros(dl.strips, dtype=wp.float32, device=device)

    return AirArrays(
        air=values(), lower=values(), upper=values(), flap=values(),
        thick=wp.zeros(dl.strips, dtype=wp.int32, device=device), keep=values(), margin=values(),
        d_alpha=values(),
        incidence=values() if coupling is None else coupling.incidence,
        difference=values() if coupling is None else coupling.difference, wet=wet)


def write_air(arrays: AirArrays, given: AirInput) -> None:
    """The inputs of a ventilated step (six copies to the device)."""
    for target, source in ((arrays.air, given.air), (arrays.lower, given.faces.lower_rad),
                           (arrays.upper, given.faces.upper_rad),
                           (arrays.flap, given.faces.flap)):
        target.assign(np.asarray(source, dtype=np.float32))
    arrays.thick.assign(np.asarray(given.faces.thick, dtype=np.int32))
    keep = np.ones(len(given.air)) if given.keep is None else given.keep
    arrays.keep.assign(np.asarray(keep, dtype=np.float32))


def launch_air_start(dl: DeviceLayout, state_incidence: wp.array, lift: RingLiftArrays,
                     arrays: AirArrays, right: wp.array, device: Any) -> None:
    """Item 1 (module docstring)."""
    wp.copy(arrays.incidence, state_incidence)
    _launch_right(dl, lift, arrays.incidence, right, device)


def _launch_right(dl: DeviceLayout, lift: RingLiftArrays, change: wp.array, right: wp.array,
                  device: Any) -> None:
    wp.launch(coupling_right, dim=dl.rings, device=device,
              inputs=[dl.ring_strip, lift.scale, lift.speed_ms, change], outputs=[right])


def launch_air_pass(dl: DeviceLayout, inputs: StepInputs, lift_dev: LiftTables,
                    gamma: wp.array, lift: RingLiftArrays, coupling: CouplingArrays | None,
                    arrays: AirArrays, right: wp.array, device: Any, *, apply: bool) -> None:
    """Item 2 (module docstring) on the circulation `gamma` of the last solve."""
    if coupling is not None:
        launch_coupling_pass(dl, inputs, lift_dev, gamma, lift, coupling, right, device,
                             apply=False)
    wp.launch(
        air_pass, dim=dl.strips, device=device,
        inputs=[dl.te_ring, dl.ring_group, dl.strip_point, inputs.rotation, inputs.position,
                inputs.surface, dl.strip_flap, dl.strip_chord_m, inputs.flap, gamma,
                lift.strip_scale, lift.strip_flap_factor, lift.strip_incidence_rad,
                lift.strip_speed_ms, lift_dev.alpha_0p, lift_dev.tau_p, lift_dev.strip_flapped,
                arrays.wet, arrays.air, arrays.lower, arrays.upper, arrays.flap,
                arrays.thick, arrays.keep, G_MS2,
                int(coupling is not None), int(apply)],
        outputs=[arrays.difference, arrays.incidence, arrays.d_alpha, arrays.margin])
    if apply:
        _launch_right(dl, lift, arrays.d_alpha, right, device)
    elif coupling is not None:
        wp.launch(coupling_residual, dim=1, device=device, inputs=[arrays.difference],
                  outputs=[coupling.residual])


def launch_air_out(dl: DeviceLayout, arrays: AirArrays, fault: wp.array, out: wp.array,
                   offset: int, state_incidence: wp.array, device: Any) -> None:
    """Item 3 (module docstring)."""
    wp.launch(air_out, dim=air_values(dl), device=device,
              inputs=[fault, arrays.incidence, arrays.margin, offset],
              outputs=[out, state_incidence])
