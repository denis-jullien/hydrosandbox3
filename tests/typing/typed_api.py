"""Wrong uses of the public surface that the type checker must refuse.

Each wrong line ends with `# expect-error[rule]`. `tests/test_pyright.py` runs basedpyright on
this file and requires each marked line to be refused with its rule, and no other error.
This file is not a test module: the wrong lines would raise if they ran.
"""

import hydrosandbox as hs


def typed_surface() -> None:
    v = hs.reference_boat()
    p = v.parts
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert plan.of(p.front_foil).chordwise == 4
    _ = p.front_fiol  # expect-error[reportAttributeAccessIssue]
    plan.of("front_foil")  # expect-error[reportArgumentType]
    plan.of(p.motor)  # expect-error[reportArgumentType]
    hs.Flap("flap_port.angle", hinge_x_over_c=0.75)  # expect-error[reportArgumentType]
    hs.Servo("s", time_constant_s=0.05, limits_rad=0.35)  # expect-error[reportArgumentType]
    hs.FrameTree().revolute("j", at_m=(0.0, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=p.rake.command)  # expect-error[reportArgumentType]
    hs.Captive({"surge": 6.0})  # expect-error[reportArgumentType]
    mesh = hs.mesh(v, plan)
    hs.build(v, mesh, hs.Config(dt_s=0.005), engine="wrap")  # expect-error[reportArgumentType]
