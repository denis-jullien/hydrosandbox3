# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `ventilation.py` holds the typed launch functions.
"""The Warp kernels of the ventilated strips (`ventilation`): the twins of `lattice_cl` for the wet
load and of `solver.ventilation.air_pass` with `cavity_number` and `ventilated_cl`. fp32."""

import warp as wp

from hydrosandbox.solver.device._surface_kernels import depth_of


@wp.kernel
def wet_load(
    te_ring: wp.array(dtype=wp.int32),
    strip_chord_m: wp.array(dtype=wp.float32),
    strip_speed_ms: wp.array(dtype=wp.float32),
    gamma: wp.array(dtype=wp.float32),
    wet_cl: wp.array(dtype=wp.float32),
):
    """One thread for each strip: `2 Gamma / (|V| c)` of the wet solve (0 at speed 0)."""
    s = wp.tid()
    speed = strip_speed_ms[s]
    value = wp.float32(0.0)
    if speed > 0.0:
        value = 2.0 * gamma[te_ring[s]] / (speed * strip_chord_m[s])
    wet_cl[s] = value


@wp.kernel
def air_pass(
    te_ring: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    strip_point: wp.array(dtype=wp.vec3),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    surface: wp.array(dtype=wp.float32),
    strip_flap: wp.array(dtype=wp.int32),
    strip_chord_m: wp.array(dtype=wp.float32),
    flap: wp.array(dtype=wp.float32),
    gamma: wp.array(dtype=wp.float32),
    strip_scale: wp.array(dtype=wp.float32),
    strip_flap_factor: wp.array(dtype=wp.float32),
    strip_incidence_rad: wp.array(dtype=wp.float32),
    strip_speed_ms: wp.array(dtype=wp.float32),
    alpha_0p: wp.array(dtype=wp.float32),
    tau_p: wp.array(dtype=wp.float32),
    strip_flapped: wp.array(dtype=wp.int32),
    strip_wet: wp.array(dtype=wp.float32),
    air: wp.array(dtype=wp.float32),
    lower: wp.array(dtype=wp.float32),
    upper: wp.array(dtype=wp.float32),
    face_flap: wp.array(dtype=wp.float32),
    gravity: float,
    coupled: int,
    apply: int,
    difference: wp.array(dtype=wp.float32),
    incidence: wp.array(dtype=wp.float32),
    d_alpha: wp.array(dtype=wp.float32),
    margin: wp.array(dtype=wp.float32),
):
    """One thread for each strip, after `strip_factors`: `solver.ventilation.air_pass`. With
    `coupled` 1 `difference` has `cl_t - cl_l` of the tables on entry (`coupling_pass`), and gets
    0 on a strip with air: the residual of part B is that of the wet strips. With `apply` 1 the
    correction goes into `incidence`."""
    s = wp.tid()
    ring = te_ring[s]
    g = ring_group[ring]
    speed = strip_speed_ms[s]
    cl_l = wp.float32(0.0)
    sigma = wp.float32(0.0)
    if speed > 0.0:
        cl_l = 2.0 * gamma[ring] / (speed * strip_chord_m[s])
        point = wp.mul(rotation[g], strip_point[s]) + position[g]
        sigma = 2.0 * gravity * wp.max(depth_of(surface, point), 0.0) / (speed * speed)
    row = strip_flap[s]
    if row < 0:
        row = flap.shape[0] - 1
    angle = flap[row]
    slope = 2.0 * wp.pi * strip_scale[s]
    tau_delta = wp.float32(0.0)
    if strip_flapped[s] != 0:
        tau_delta = strip_flap_factor[s] * tau_p[s] * angle
    correction = incidence[s]
    alpha_0v = alpha_0p[s] - strip_incidence_rad[s]
    alpha_e = cl_l / slope + alpha_0v - tau_delta - correction
    wet = slope * (alpha_e - alpha_0v + tau_delta)
    if coupled != 0:
        wet = cl_l + difference[s]
    amount = air[s]
    side = wp.float32(1.0)
    face = lower[s]
    if amount < 0.0:
        side = wp.float32(-1.0)
        face = upper[s]
    cavity = 0.5 * wp.pi * (side * (alpha_e + face_flap[s] * angle) + face) + sigma
    target = side * wp.min(side * wet, cavity)
    change = wet + wp.abs(amount) * (target - wet) - cl_l
    step = change / slope
    past = side * wet - cavity
    if amount == 0.0 and coupled == 0:
        step = -correction
    if strip_wet[s] == 0.0:
        change = wp.float32(0.0)
        step = wp.float32(0.0)
        past = wp.float32(0.0)
    if coupled != 0:
        if amount != 0.0:
            change = wp.float32(0.0)
        difference[s] = change
    margin[s] = past
    d_alpha[s] = step
    if apply != 0:
        incidence[s] = correction + step


@wp.kernel
def air_out(
    fault: wp.array(dtype=wp.int32),
    incidence: wp.array(dtype=wp.float32),
    wet_cl: wp.array(dtype=wp.float32),
    margin: wp.array(dtype=wp.float32),
    offset: int,
    out: wp.array(dtype=wp.float32),
    state_incidence: wp.array(dtype=wp.float32),
):
    """One thread for each of `3 S` values into `out` from `out[offset]`: the summed corrections,
    the wet load and the margin. With no fault the corrections also go into the state."""
    i = wp.tid()
    strips = incidence.shape[0]
    at = offset + i  # pyright: ignore[reportOperatorIssue]
    block = i // strips  # pyright: ignore[reportOperatorIssue]
    s = i - block * strips  # pyright: ignore[reportOperatorIssue]
    if block == 0:
        out[at] = incidence[s]
        if fault[0] == 0:
            state_incidence[s] = incidence[s]
    elif block == 1:
        out[at] = wet_cl[s]
    else:
        out[at] = margin[s]
