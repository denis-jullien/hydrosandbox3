"""Wrong uses of the public surface that the type checker must refuse.

Each wrong line ends with `# expect-error[rule]`. `tests/test_pyright.py` runs basedpyright on
this file and requires each marked line to be refused with its rule, and no other error.
This file is not a test module: the wrong lines would raise if they ran.
"""

import hydrosandbox as hs


def typed_surface() -> None:
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert plan.part(v, "front_foil").chordwise == 4
    foil: hs.Foil = v.part("front_foil", hs.Foil)  # with a kind: the part has the kind
    assert foil.sections and v.thing("rake", hs.Joint).command.name == "rake_cmd"
    whole: hs.Part = v.part("front_foil")  # with no kind: the union of the part classes
    assert whole.name == "front_foil"
    _ = v.part("front_foil").sections  # expect-error[reportAttributeAccessIssue]
    _ = v.part("front_foil", "Foil")  # expect-error[reportArgumentType]
    plan.part(v, v.part("front_foil", hs.Foil))  # expect-error[reportArgumentType]
    plan.with_part("rudder", chordwise="4")  # expect-error[reportArgumentType]
    hs.Solve(0.005, 6.0, (4.0, 10.0), engine="wrap")  # expect-error[reportArgumentType]
    hs.Flap("flap_port", "0.75", limits_rad=(-0.3, 0.3))  # expect-error[reportArgumentType]
    hs.Joint("j", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=0.35)  # expect-error[reportArgumentType]
    hs.FirstOrder("a", v.part("front_foil", hs.Foil), 0.05)  # expect-error[reportArgumentType]
    flaps: list[hs.Flap] = [hs.Flap("flap_port", 0.75, limits_rad=(-0.3, 0.3))]
    hs.FirstOrder("flaps", flaps, 0.05)  # a list of one kind of thing is a sequence of things
    hs.Propeller("p", 0.1, (0.0, 0.0, 0.0), limits_revps=(0.0, 1.0))  # expect-error[reportArgumentType]
    joint: hs.Joint = v.thing("rake", hs.Joint)  # with a kind: the thing has the kind
    hs.Foil("f", sections=foil.sections, on=joint)
    hs.Foil("f", sections=foil.sections, on=joint.angle)  # expect-error[reportArgumentType]
    hs.Captive({"surge": 6.0})  # expect-error[reportArgumentType]
    mesh = hs.mesh(v, plan)
    hs.build(v, mesh, mesh.solve, engine="reference")  # expect-error[reportCallIssue]
